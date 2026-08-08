from __future__ import absolute_import, print_function
from collections import defaultdict, OrderedDict

import csv
import itertools
from itertools import islice
import operator
from decimal import Decimal
from flask import current_app
import os
import logging
import requests
import time
import json

from datetime import (
    datetime,
    date
)

from .core import (
    db,
)

from sqlalchemy.sql import (
    and_
)

from .models import (
    KINDS_OF_EXCIPIENTS,
    Excipient,
    MolecularExcipient,
    NonExcipient,
    ExcipientSynonym,
    ExcipientDosage,
    load_substance_data_from_zinc,
    load_zincids_for_substances,
    populate_brand_and_substance_table,
    # populate_brand_details_table,
    load_data_from_fda,
    Brand,
    ExcipientFunction,
    RegulatoryStatus,
    Substance,
    BrandExcipientMap,
    SubstanceBrandMap
)

def init_db():
    logging.warn("Populating the database")
    db.create_all()


def wipe_all_data(yes_really=False, logger=logging):
    logger.warn("Deleting ALL excipient data!")
    wipe_annotations_data(yes_really=None, logger=logging)
    wipe_excipients(yes_really=None, logger=logger)

    if yes_really in ('yes', True):
        db.session.commit()
    elif yes_really is not None:
        db.session.rollback()
        logger.error("Aborting! Make sure you really mean it next time (-y yes)")


def wipe_excipients(yes_really=False, logger=logging):
    logger.warn("Deleting ALL excipients!")
    db.session.query(NonExcipient).delete()
    db.session.query(MolecularExcipient).delete()
    db.session.query(Excipient).delete()

    if yes_really in ('yes', True):
        db.session.commit()
    elif yes_really is not None:
        db.session.rollback()
        logger.error("Aborting! Make sure you really mean it next time (-y yes)")


def wipe_annotations_data(yes_really=False, logger=logging):
    """
    :param yes_really: Confirm
    :param logger: Logger to write to
    :return:
    """
    logger.warn("Deleting ALL excipient annotations data!")
    db.session.query(ExcipientSynonym).delete()
    db.session.query(ExcipientDosage).delete()

    if yes_really in ('yes', True):
        db.session.commit()
    elif yes_really is not None:
        db.session.rollback()
        logger.error("Aborting! Make sure you really mean it next time (-y yes)")


def init_excipient_data(source, kind, check=False, logger=logging):
    logger.info("Loading {} excipient data to database".format(kind))
    cls = KINDS_OF_EXCIPIENTS[kind]

    is_molecular = hasattr(cls, 'structure')
    is_zinc = hasattr(cls, 'zinc_sub_ids')
    is_reasoned = hasattr(cls, 'reason')

    reader = csv.DictReader(source)

    logger.debug('Loading: {}'.format(' '.join([
        ('molecular' if is_molecular else 'non-molecular'),
        'excipients',
        ('identifiable in zinc' if is_zinc else 'not in zinc'),
        ('with reasons' if is_reasoned else 'without reasons'),
    ])))
    seen = 0
    failed = 0
    skipped = 0
    for row in reader:

        entity = {}
        entity['name'] = row.get('name')

        if 'token' in row:
            entity['token'] = cls.string_to_token(row['token'])

        if is_molecular:
            smiles = row.get('smiles', row.get('structure', None))
            entity['smiles'] = smiles

        if is_zinc:
            zinc_ids = row.get('zinc_id', row.get('zinc_ids', '')).split()
            sub_ids = [int(zid.replace('ZINC', '').lstrip('0')) for zid in zinc_ids]
            entity['zinc_sub_ids'] = sub_ids

        if is_reasoned:
            reason = row.get('reason', None)
            entity['reason'] = reason

        if not entity['name']:
            failed += 1
        else:
            instance = cls(**entity)
            if not check or db.session.query(Excipient).filter(Excipient.token == instance.token).first() is None:
                db.session.add(instance)
                seen += 1
            else:
                skipped += 1

    logger.info("Adding {:d} excipients (skipped {:d}, failed {:d})".format(seen, skipped, failed))
    db.session.commit()


def pull_zinc_data(zinc_api_base=None,
                   ids_file=None,
                   wipe=True,
                   verbose=False, logger=logging):
    zinc_api_base = zinc_api_base or current_app.config.get('ZINC_SIMILARITY_API_BASE', 'http://zinc15.docking.org')
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)
            request_logger = logging.getLogger("requests.packages.urllib3")
            request_logger.setLevel(logging.DEBUG)

    unchanged = updated = failed = 0
    chunk_size = 10

    zinc_substance_endpoint = 'substances/subsets/all.json'
    zinc_excipients = db.session.query(MolecularExcipient)\
                        .filter(MolecularExcipient.zinc_sub_ids != [])\
                        .yield_per(chunk_size)

    if ids_file:
        sub_ids = [int(sub_id.strip()) for sub_id in ids_file if sub_id.strip()]
        zinc_excipients = zinc_excipients.filter(MolecularExcipient.zinc_sub_ids.overlap(sub_ids))

    excipient_chunks = _grouper(zinc_excipients, chunk_size)

    expected_sub_ids = set()
    received_sub_ids = set()
    sub_id_to_excipients = defaultdict(list)

    for chunk_number, chunk in enumerate(excipient_chunks, start=1):
        query_sub_ids = set()
        for excipient in filter(None, chunk):
            if wipe:
                excipient.zinc_cache = None
            for sub_id in excipient.zinc_sub_ids:
                sub_id_to_excipients[sub_id].append(excipient)
                query_sub_ids.add(sub_id)
                expected_sub_ids.add(sub_id)

        logger.debug("Retrieving ZINC data for chunk #{:d} ({:d} excipients)".format(chunk_number, len(chunk)))
        zinc_data, zinc_download = load_substance_data_from_zinc(query_sub_ids,
                                                                zinc_api_base=zinc_api_base,
                                                                zinc_path=zinc_substance_endpoint)
        if zinc_data is None:
            logger.warn("Failed to parse response for chunk {:d}. Skipping".format(chunk_number))
            logger.debug(zinc_download.text)
            continue

        for substance in zinc_data:
            sub_id = substance.pop('sub_id')
            received_sub_ids.add(sub_id)
            try:
                substance_excipients = sub_id_to_excipients[sub_id]
            except KeyError:
                logger.warn("Excipeint ZINC ID/Retrieved ZINC ID Miss-match {:d}".format(sub_id))
                continue

            for excipient in substance_excipients:
                if not excipient.zinc_cache:
                    excipient.zinc_cache = [substance]
                elif substance in excipient.zinc_cache:
                    unchanged += 1
                else:
                    excipient.zinc_cache.append(substance)
                    updated += 1
                    logger.debug("Updated {} with data from {!r}".format(excipient.name, sub_id))

    unresolved = expected_sub_ids.symmetric_difference(received_sub_ids)

    logger.info("Updated {} excipients with ZINC data ({} failed, {} unchanged)".format(updated, failed, unchanged))
    if unresolved:
        failed_excipients = [excipient for sub_id in unresolved for excipient in sub_id_to_excipients.get(sub_id, ())]
        logger.warn("Failed to update the following excipients: \n{}".format(
            '\n'.join(['\t{}: {!r}'.format(e.name, e.zinc_sub_ids) for e in failed_excipients])
        ))
    db.session.commit()

def pull_substance_zincids(zinc_api_base=None, wipe=False, verbose=False, logger=logging):

    zinc_api_base = zinc_api_base or current_app.config.get('ZINC_SIMILARITY_API_BASE', 'http://zinc15.docking.org')
    zinc_substance_endpoint = 'substances/subsets/all.json'

    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    if wipe:
        logger.warn("Wiping zincid and smiles from substance table in 3 seconds... Ctrl-C to abort")
        time.sleep(3)
        db.session.query(Substance).update({"zincids" : None, "structure" : None})
        db.session.flush()

    substances = db.session.query(Substance).order_by(Substance.substance_id)
    updated = 0
    failed = 0
    unchanged = 0
    for substance in substances:
        name = str((substance.name)).lower()
        logger.debug("Retrieving ZINC data {:} substances".format(name))
        query_name = str(substance.name).lower()
        zinc_data, zinc_download = load_zincids_for_substances(query_name,
                                                                zinc_api_base=zinc_api_base,
                                                                zinc_path=zinc_substance_endpoint)

        if zinc_data is None:
            logger.warn("Failed to parse response for substance {}. Skipping".format(query_name))
            failed += 1
            logger.debug(zinc_download.text)
            continue

        name_found = False
        for substance in zinc_data:
            sub_id = int(substance.pop('sub_id'))
            smiles = str(substance.pop('smiles'))
            received_names = substance.pop('names')

            for received_name in received_names:
                if received_name.lower() == name:
                    name_found = True

            if name_found:
                db.session.query(Substance).filter(Substance.name==name.upper()).update({"zincids": sub_id, "structure": smiles})
                updated += 1
                logger.debug("Updated {} with data from {!r}".format(name, sub_id))

            else:
                unchanged += 1
                logger.debug("wrong name matching, not updating the substance: {}".format(name))


    logger.info("Updated {} substances with ZINC_ID and SMILES ({} failed, {} unchanged)".format(updated, failed, unchanged))

    db.session.commit()


# this is not used anymore. This is useful if you crawl the openfda api to extract brand and substance data. But we download the json file from their page instead of using the api
def pull_brand_and_substance_data(fda_api_base=None, wipe=False, verbose=False, logger=logging):
    """ pulls brand data, generic_name, route and manufacturer data from fda website
        for all excipients name from excipients database.
        It then inserts the data in Brand table of Excipient database"""
    fda_api_base = fda_api_base
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)
            request_logger = logging.getLogger("requests.packages.urllib3")
            request_logger.setLevel(logging.DEBUG)

    if wipe:
        logger.warn("Wiping all brand data in 3 seconds... Ctrl-C to abort")
        time.sleep(3)
        db.session.query(Brand).delete()
        db.session.query(Substance).delete()
        db.session.flush()
    searchby='inactive_ingredient'
    fda_drug_endpoint = 'drug/label.json'
    # excipients = db.session.query(Excipient.excipient_id, Excipient.name).filter(Excipient.excipient_id > 200).order_by(Excipient.excipient_id)
    excipients = db.session.query(Excipient.excipient_id, Excipient.name).order_by(Excipient.excipient_id)

    total_brand, total_substance, total_brand_excipient, total_substance_brand  = 0, 0, 0, 0
    count_brand, count_substance, count_substance_brand, count_brand_excipient = 0, 0, 0, 0

    for excipient in excipients:
        query_name = (excipient.name).replace('&','')
        excipient_id= excipient.excipient_id

        logger.debug("Retrieving FDA brand data for excipient : {:s}".format(query_name))

        repeat, remainder = 0, 0
        skip = 0
        fda_json_data, fda_brand_download = load_data_from_fda(searchby, query_name, skip=0, fda_api_base=fda_api_base, fda_path=fda_drug_endpoint)
        if fda_json_data is None:
            logger.warn("Failed to parse response for excipient: {:s}. Skipping".format(excipient.name))
            logger.debug(fda_brand_download.text)
            continue
        else:
            meta = fda_json_data['meta']
            if meta['results']:
                total = meta['results']['total']
                limit = meta['results']['limit']

                # if total > 500 :
                #     total = 500
                if total > limit:
                    repeat = total / limit - 1
                    remainder = total % limit

            count_brand, count_brand_excipient, count_substance, count_substance_brand = populate_brand_and_substance_table(fda_json_data, excipient_id, logger=logging)
            total_brand += count_brand
            total_substance += count_substance
            total_brand_excipient += count_brand_excipient
            total_substance_brand += count_substance_brand

        for i in xrange(repeat):
            skip += 100
            fda_json_data, fda_brand_download = load_data_from_fda(searchby, query_name, skip=skip, fda_api_base=fda_api_base, fda_path=fda_drug_endpoint)
            if fda_json_data is None:
                logger.warn("Failed to parse response for excipient: {:s}. Skipping".format(excipient.name))
                logger.debug(fda_brand_download.text)
                continue
            else:
                count_brand, count_brand_excipient, count_substance, count_substance_brand = populate_brand_and_substance_table(fda_json_data, excipient_id, logger=logging)
                total_brand += count_brand
                total_substance += count_substance
                total_brand_excipient += count_brand_excipient
                total_substance_brand += count_substance_brand

        if remainder:
            skip += 100
            fda_json_data, fda_brand_download = load_data_from_fda(searchby, query_name, skip=skip, fda_api_base=fda_api_base, fda_path=fda_drug_endpoint)
            if fda_json_data is None:
                logger.warn("Failed to parse response for excipient: {:s}. Skipping".format(excipient.name))
                logger.debug(fda_brand_download.text)
                continue
            else:
                count_brand, count_brand_excipient, count_substance, count_substance_brand = populate_brand_and_substance_table(fda_json_data, excipient_id, logger=logging)
                total_brand += count_brand
                total_substance += count_substance
                total_brand_excipient += count_brand_excipient
                total_substance_brand += count_substance_brand


    db.session.commit()
    logger.debug("Finished to populate brand table. {} Entries had been inserted".format(total_brand))
    logger.debug("Finished to populate substance table. {} Entries had been inserted".format(total_substance))
    logger.debug("Finished to populate brand_excipient relationship table. {} Entries had been inserted".format(total_brand_excipient))
    logger.debug("Finished to populate substance_brand relationship table. {} Entries had been inserted".format(total_substance_brand))


def parse_fda_label_data(source, wipe=False, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)
    if wipe:
        logger.warn("Wiping all brand and substance table data in 3 secondes.... Ctrl-C to abort")
        time.sleep(3)
        db.session.query(BrandExcipientMap).delete()
        db.session.query(SubstanceBrandMap).delete()
        db.session.query(Brand).delete()
        db.session.query(Substance).delete()
        db.session.flush()

    # with open(source) as json_file:
    fda_json_data=json.load(source)

    total_brand, total_substance, total_brand_excipient, total_substance_brand, total_empty_app_number, total_app_with_part  = 0, 0, 0, 0, 0, 0
    count_brand, count_substance, count_substance_brand, count_brand_excipient, count_empty_app_number, count_app_with_part = 0, 0, 0, 0, 0, 0

    count_brand, count_brand_excipient, count_substance, count_substance_brand, count_empty_app_number, count_app_with_part = populate_brand_and_substance_table(fda_json_data, logger=logging)

    total_brand += count_brand
    total_substance += count_substance
    total_brand_excipient += count_brand_excipient
    total_substance_brand += count_substance_brand
    total_empty_app_number += count_empty_app_number
    total_app_with_part += count_app_with_part
    db.session.commit()

    logger.debug("Finished to populate brand table. {} Entries had been inserted".format(total_brand))
    logger.debug("Finished to populate substance table. {} Entries had been inserted".format(total_substance))
    logger.debug("Finished to populate brand_excipient relationship table. {} Entries had been inserted".format(
        total_brand_excipient))
    logger.debug("Finished to populate substance_brand relationship table. {} Entries had been inserted".format(
        total_substance_brand))
    logger.debug("There are {} Products that don't have application_number".format(total_empty_app_number))
    logger.debug("There are {} Products that have application_number starting with 'part'".format(total_app_with_part))

def parse_approval_date_and_status(source, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    reader = csv.DictReader(source, delimiter='~')

    for row in reader:
        nda_id = row.get('Appl_No')
        date = row.get('Approval_Date')
        status = row.get('Type')

        try:
            formatted_date = datetime.strptime(date, "%b %d, %Y").date()
        except ValueError:
            pass

        if nda_id:
            brands=db.session.query(Brand).filter(Brand.nda_id.like("%"+nda_id))

            for brand in brands:
                if brand.approval_date:
                    if brand.approval_date < formatted_date:
                        brand.approval_date= formatted_date
                        brand.status = status
                else:
                    brand.approval_date = formatted_date
                    brand.status = status
                db.session.add(brand)
                db.session.commit()

    # db.session.commit()

    logger.debug("Finished to populate status and approval_date in Brand table")

def check_orange_book(source, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    orange_book_count = '/home/enkhjargal/PycharmProjects/Excipients/data/orange_book_count'
    count_missing = 0
    reader = csv.DictReader(source, delimiter='~')

    for row in reader:
        nda_id = row.get('Appl_No')

        if nda_id:
            brands = db.session.query(Brand).filter(Brand.nda_id.like("%" + nda_id)).all()

            if not brands:
                count_missing +=1
                with open(orange_book_count, 'a+') as count:
                    try:
                        count.write('NDA_ID: ' + str(nda_id))
                        count.write('\n')
                    except UnicodeDecodeError as e:
                        pass

    with open(orange_book_count, 'a+') as count:
        try:
            count.write('in total: ' + str(count_missing))
        except UnicodeDecodeError as e:
            pass

def parse_function_definition(source, wipe=False, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    if wipe:
        logger.warn("Wiping all excipient function definitions in 3 seconds... Ctrl-C to abort")
        time.sleep(3)
        db.session.query(ExcipientFunction).delete()
        db.session.flush()

    reader = csv.DictReader(source)

    for row in reader:

        function = ExcipientFunction(function_type=str(row['abbreviation']),
                                     function_comment=str(row['definition']))

        db.session.add(function)
        logger.debug("Entered function definition {} type and {} definition".format(function.function_type,
                                                                         function.function_comment))

    db.session.commit()
    logger.debug("Finished to populate the excipients function table")

def parse_status_definition(source, wipe=False, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    if wipe:
        logger.warn("Wiping all status definitions in 3 seconds... Ctrl-C to abort")
        time.sleep(3)
        db.session.query(RegulatoryStatus).delete()
        db.session.flush()

    reader = csv.DictReader(source)

    for row in reader:

        status = RegulatoryStatus(status_type=row['type'],
                                     status_comment=row['effect'])

        db.session.add(status)
        logger.debug("Entered status definition {} type and {} comment".format(status.status_type,
                                                                         status.status_comment))

    db.session.commit()
    logger.debug("Finished to populate the excipients regulatory status table")


def load_color_additives_relationship(source, wipe=False, verbose=False, logger=logging):
        if verbose:
            if logger is logging:
                logging.basicConfig(level=logging.DEBUG)
            else:
                logger.setLevel(logging.DEBUG)

        # if wipe:
        #     logger.warn("Wiping all function and status relations in 3 seconds... Ctrl-C to abort")
        #     time.sleep(3)
        #     db.session.query().delete()
        #     db.session.query().delete()
        #     db.session.flush()

        function_count = 0

        function = db.session.query(ExcipientFunction).filter(ExcipientFunction.function_type == 'DYE').first()
        logger.debug('function_id : {}, type: {}'.format(function.function_id, function.function_type))
        for line in source:

            parts = line.lstrip().split('- ')
            name = parts[0].split('(')[0].rstrip()
            name=name.replace('#', 'no. ').replace(' Aluminum', '--Aluminum').upper()

            excipient = db.session.query(Excipient).filter(Excipient.name == name).first()

            if excipient is not None:
                logger.debug('excipient_id : {}, token: {}, and status: {}'.format(excipient.excipient_id, excipient.token,
                                                                          excipient.status))

                if function is not None:
                        function.excipients.append(excipient)
                        function_count += 1
                        logger.debug(
                            "Updated Excipient {} , excipient_id {}, with function_type {}".format(excipient.token,
                                                                                                   excipient.excipient_id,
                                                                                                   function.function_type))

        db.session.commit()
        logger.debug("Finished populating the dye relations. Updated {} excipient_function".format(function_count))


def load_function_and_status_relationship(source, wipe=False, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    # if wipe:
    #     logger.warn("Wiping all function and status relations in 3 seconds... Ctrl-C to abort")
    #     time.sleep(3)
    #     db.session.query().delete()
    #     db.session.query().delete()
    #     db.session.flush()


    function_count = 0
    status_count = 0
    for line in source:
            type_list = []
            parts = line.lstrip().split('-')
            name = parts[0].split('(')[0].rstrip()
            token = name.replace(' ','_').replace('-','_').lower()
            excipient = db.session.query(Excipient).filter(Excipient.token == token).first()

            if excipient is not None:
                logger.debug('************* excipient: {}, {}, {}'.format(excipient.excipient_id, excipient.token, excipient.status))

                for part in islice(parts, 1, None):
                    words = part.split()
                    for word in words:
                        if word.isupper():
                            types = word.replace(',', '').split('/')
                            for type in types:
                                type_list.append(type)
                if type_list is None:
                    continue
                for type in type_list:
                    print (type)
                    function_type=ExcipientFunction.query.filter_by(function_type=type).first()
                    if function_type is not None:
                        function_type.excipients.append(excipient)
                        function_count+=1
                        logger.debug("Updated Excipient {} , excipient_id {}, with function_type {}".format(excipient.token, excipient.excipient_id,function_type.function_type))

                    else:
                        status_type = RegulatoryStatus.query.filter_by(status_type=type).first()
                        if status_type is not None:
                            excipient.status_fk=status_type.status_id
                            status_count += 1
                            logger.debug("Updated Excipient {} with status_type {}".format(excipient.token, status_type.status_type))


    db.session.commit()
    logger.debug("Finished populating the function and status data with function_relation {} and status_relation {}".format(function_count, status_count))


def annotate_excipients(source, wipe=False, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    missing_excipients = []
    not_found = annotated = failed = 0

    if wipe:
        logger.warn("Wiping all excipient synonyms and routes in 3 seconds... Ctrl-C to abort")
        time.sleep(3)
        db.session.query(ExcipientSynonym).delete()
        db.session.query(ExcipientDosage).delete()
        db.session.flush()

    reader = csv.DictReader(source)
    grouped_by_name = itertools.groupby(reader, key=operator.itemgetter('name'))

    for name, routes in grouped_by_name:
        excipient = db.session.query(Excipient).filter(Excipient.name == name).first()

        if excipient is None:
            not_found += 1
            missing_excipients.append(name)
            continue

        excipient.raw_data = excipient.raw_data or []
        synonyms = defaultdict(set)

        for row in routes:
            cas = row.get('cas', None)
            unii = row.get('unii', None)
            dosage_amount = row.get('potency_amount', None)
            dosage_units = row.get('potency_unit', None)

            route = row.get('route')
            form = row.get('form')

            excipient.raw_data.append(row)

            if dosage_amount:
                dosage_amount = Decimal(dosage_amount)
                if not dosage_units:
                    dosage_units = None
            else:
                dosage_amount = None
                dosage_units = None

            if cas:
                synonyms['CAS'].add(cas)

            if unii:
                synonyms['UNII'].add(unii)

            if not form or not route:
                failed += 1
                continue

            dosage = ExcipientDosage(route=route,
                                     form=form,
                                     potency_amount=dosage_amount,
                                     potency_units=dosage_units)

            if dosage not in excipient.dosages:
                excipient.dosages.append(dosage)

        for kind, values in synonyms.items():
            for value in values:
                if kind and value:
                    synonym = ExcipientSynonym(kind=kind, value=value)
                    excipient.synonym_entries.append(synonym)

        annotated += 1
        logger.debug("Updated {}. {!r} dosages and {!r} synonyms".format(excipient.name,
                                                                         len(excipient.dosages),
                                                                         len(excipient.synonyms)))

    logger.info("Updated {} excipients with ZINC data ({} failed, {} not found)".format(annotated, failed, not_found))
    if missing_excipients:
        logger.warn("Failed find the following excipients: \n{}".format(
            '\n'.join(['\t{}'.format(e) for e in missing_excipients])
        ))
    db.session.commit()


def find_similar_in_zinc(smiles,
                         subset='for-sale',
                         threshold=70,
                         count=6,
                         zinc_api_base=None):
    if isinstance(subset, (tuple, list)):
        subset = '+'.join(subset)

    if count is None:
        count = 'all'

    zinc_api_base = zinc_api_base or current_app.config.get('ZINC_SIMILARITY_API_BASE', 'http://zinc15.docking.org')
    url = '{}/substances/subsets/{}.json'.format(zinc_api_base, subset)
    params = {
        'ecfp4_fp-tanimoto-{:d}'.format(threshold): smiles,
        'output_fields': ['smiles', 'short_zinc_id', 'preferred_name', 'purchasability', 'features', 'similarity'],
        'count': count,
    }
    response = requests.get(url, params=params)

    try:
        found = response.json()
    except ValueError:
        found = []

    for row in found:
        if row['purchasability'] == 'Premier':
            row['purchasability'] = 'In-Stock'
        row['features'] = row['features'] or []

    return found


def _grouper(iterable, n, fillvalue=None):
    "Collect data into fixed-length chunks or blocks"
    # grouper('ABCDEFG', 3, 'x') --> ABC DEF Gxx
    args = [iter(iterable)] * n
    return itertools.izip_longest(fillvalue=fillvalue, *args)


def write_substances_to_records(substances, name=False):
    # smiles, name, route, form, cas, unii, potency_amount, potency_unit

    for substance in substances:
        if name:
            name = substance.name

            yield OrderedDict([
                ('name', name)
            ])

def format_casnumbers(logger=logging):
    synonyms = db.session.query(ExcipientSynonym).all()
    updated = 0
    for synonym in synonyms:
        if synonym.kind == 'CAS':
            value = str(synonym.value)
            new_value = value[:-3] + '-' + value[-3:-1] + '-' + value[-1]
            db.session.query(ExcipientSynonym).filter(ExcipientSynonym.synonym_id == synonym.synonym_id).update({"value": new_value})
            updated += 1
            # logger.debug("Updated {} with data from {!r}".format(name, sub_id))

    db.session.commit()

def parse_synonym_names(source, verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)

    for line in source:
        words = line.split('\t')
        name = words[0]
        unii = words[2]

        excipientSynonym = ExcipientSynonym.query.filter(and_(ExcipientSynonym.kind == 'UNII', ExcipientSynonym.value == unii)).first()
        if excipientSynonym:
            excipient_id = excipientSynonym.excipient_fk
            new_synonym = ExcipientSynonym(excipient_fk=excipient_id,
                                           kind='COMPOUND',
                                           value =name)

            db.session.add(new_synonym)
            logger.debug("Entered a new synonym with name {} and excipient_fk {} ".format(new_synonym.value, new_synonym.excipient_fk))

    db.session.commit()
    logger.debug("Finished to add synonym names to ExcipientSynonym table")


def write_excipients_to_records(excipients, name=False):
    # smiles, name, route, form, cas, unii, potency_amount, potency_unit
    only_name = name
    for excipient in excipients:
        if only_name:
            name = excipient.name

            yield OrderedDict([
                ('name', name)
            ])
        else:
            if excipient.excipient_id:
                name = excipient.name
                status = 'deprecated' if excipient.deprecated else 'current'

                smiles  = getattr(excipient, 'smiles', '')
                zinc = ' '.join(getattr(excipient, 'zinc_ids', ()))

                cas = ' '.join(s.value for s in excipient.synonym_entries if s.kind == 'CAS')
                unii = ' '.join(s.value for s in excipient.synonym_entries if s.kind == 'UNII')

                dosages = excipient.dosages


                if dosages:
                    for dosage in excipient.dosages:
                        yield OrderedDict([
                            ('smiles', smiles),
                            ('name', name),
                            ('cas', cas),
                            ('unii', unii),
                            ('zinc', zinc),
                            ('route', dosage.route),
                            ('form', dosage.form),
                            ('potency_amount', dosage.potency_amount),
                            ('potency_units', dosage.potency_units),
                            ('status', status),
                        ])
                else:
                    yield OrderedDict([
                        ('smiles', smiles),
                        ('name', name),
                        ('cas', cas),
                        ('unii', unii),
                        ('zinc', zinc),
                        ('route', ''),
                        ('form', ''),
                        ('potency_amount', ''),
                        ('potency_units', ''),
                        ('status', status),
                    ])


def write_brands_to_records(brands):
    # brand_name, manufacturer, route, excipients, substances

    for brand in brands:

        if brand.brand_id:

            name = brand.name
            manufacturer  = getattr(brand, 'manufacturer', '')
            route = getattr(brand, 'route', '')
            if brand.excipients:
                excipients = ', '.join(excipient.name for excipient in brand.excipients)
            else:
                excipients = ''

            if brand.substances:
                substances = ', '.join(substance.name for substance in brand.substances)
            else:
                substances = ''

            yield OrderedDict([
                ('brand_name', name),
                ('manufacturer', manufacturer),
                ('route', route),
                ('excipients', excipients),
                ('substances', substances),
            ])

def write_substances_to_records(substances):
    # substance_name, structure, zincids, brand

    for substance in substances:

        if substance.substance_id:

            name = substance.name
            try:
                structure = substance.structure.as_smiles if substance.structure is not None else ''
            except (ValueError, Exception):
                structure = ''
            zincids = substance.zincids if substance.zincids is not None else ''
            brands = ', '.join(brand.name for brand in substance.brands.all())

            yield OrderedDict([
                ('substance_name', name),
                ('structure', structure),
                ('zincids', zincids),
                ('brands', brands),
            ])


def write_excipient_to_substance_to_records(excipient, substances):
    # excipient_name, substance, zincid, smiles
        excipient_name = excipient.name

        if substances:
            for substance in substances:
                smiles = substance.structure
                if substance.zincids is not None:
                    zincid = 'ZINC'+str(substance.zincids)
                else: zincid = ''
                substance = substance.name
                yield OrderedDict([
                    ('excipient_name', excipient_name),
                    ('substances', substance),
                    ('zincid', zincid),
                    ('smiles', smiles),
                 ])
