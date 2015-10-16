from __future__ import absolute_import, print_function

import csv
import itertools
import os
import logging
import requests

from .core import db
from . import models
from excipients.models import (
    Excipient,
    KINDS_OF_EXCIPIENTS,
    MolecularExcipient,
)


def init_db():
    db.create_all()


def wipe_all_data(yes_really=False, logger=logging):
    logger.warn("Deleting ALL excipient data!")
    models.ExcipientSynonym.query.delete()
    models.NonExcipient.query.delete()
    models.MolecularExcipient.query.delete()
    models.Excipient.query.delete()

    if yes_really == 'yes':
        db.session.commit()
    else:
        db.session.rollback()
        logger.error("Aborting! Make sure you really mean it next time")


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
        entity['name'] = row['name']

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

        instance = cls(**entity)
        if not check or db.session.query(Excipient).filter(Excipient.token == instance.token).first() is None:
            db.session.add(instance)
            seen += 1
        else:
            skipped += 1


    logger.info("Adding {:d} excipients (skipped {:d})".format(seen, skipped))
    db.session.commit()


def pull_zinc_data(zinc_api_base='http://zinc15.docking.org', verbose=False, logger=logging):
    if verbose:
        if logger is logging:
            logging.basicConfig(level=logging.DEBUG)
        else:
            logger.setLevel(logging.DEBUG)
            request_logger = logging.getLogger("requests.packages.urllib3")
            request_logger.setLevel(logging.DEBUG)

    failed_excipients = []
    unchanged = updated = failed = 0

    zinc_url = os.path.join(zinc_api_base, 'substances/subsets/all.json')
    zinc_excipients = db.session.query(MolecularExcipient)\
                        .filter(MolecularExcipient.zinc_sub_ids != [])\
                        .yield_per(10)

    for excipient in zinc_excipients:
        try:
            zinc_data = load_substance_data_from_zinc(excipient.zinc_sub_ids, zinc_url=zinc_url)
        except ValueError as e:
            logger.warn("Failed to parse response for {} ({}): {}".format(
                excipient.name,
                ' '.join(map(str, excipient.zinc_sub_ids)),
                str(e)
            ))
            failed_excipients.append(excipient)
            failed += 1
        else:
            if zinc_data == excipient.zinc_cache:
                unchanged += 1
            else:
                logger.debug("Updated {} with data from {}".format(excipient.name, zinc_ids))
                excipient.zinc_cache = zinc_data
                updated += 1

    logger.notice("Updated {} excipients with ZINC data ({} failed, {} unchanged)".format(updated, failed, unchanged))
    if failed_excipients:
        logger.warn("Failed to update the following excipients: \n{}".format(
            '\n'.join(['\t{}: {!r}'.format(e.name, e.zinc_sub_ids) for e in failed_excipients])
        ))
    db.session.commit()


def _grouper(iterable, n, fillvalue=None):
    "Collect data into fixed-length chunks or blocks"
    # grouper('ABCDEFG', 3, 'x') --> ABC DEF Gxx
    args = [iter(iterable)] * n
    return itertools.izip_longest(fillvalue=fillvalue, *args)