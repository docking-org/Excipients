#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Flask-Script provides support for writing external scripts that belong
outside the web application itself. Define and add commands that can be
called from the command line to a Manager instance:

"""

from __future__ import print_function
import argparse

import sys

import itertools
from flask import current_app
from flask.ext.script import (
    Manager,
    Shell,
    Server,
)
from flask.ext.migrate import MigrateCommand

from excipients import (
    actions,
    app,
    db,
    models,
)
from excipients.models import KINDS_OF_EXCIPIENTS, Excipient, MolecularExcipient, NonExcipient, Substance

manager = Manager(app)
TEST_CMD = "py.test tests"


def _add_namespace_to_context(namespace, context):
    for name, obj in namespace.__dict__.items():
        context[name] = obj
    return context


def _make_context():
    """Return context dict for a shell session so you can access
    app, db, and the User model by default.
    """
    context = {}
    _add_namespace_to_context(models, context)
    context.update(app=app, db=db)
    return context


@manager.command
def init_db():
    """
    :return:
    """
    return actions.init_db()


@manager.option('-y', '--yes-really', help="'yes' for I'm sure I want to clear the database")
def wipe_all_data(yes_really=False):
    """
    Erase all data in the database
    :param yes_really: must be 'yes' to confirm
    :return:
    """
    return actions.wipe_all_data(yes_really=yes_really)


@manager.option('-y', '--yes-really', help="'yes' for I'm sure I want to clear the database")
def wipe_annotations_data(yes_really=False):
    """
    Erase all annotations in the database
    :param yes_really: must be 'yes' to confirm
    :return:
    """
    return actions.wipe_annotations_data(yes_really=yes_really)


@manager.option('excipients',
                type=argparse.FileType('r'),
                default='-',
                help='Excipient source file (*.csv with headers)')
@manager.option('kind',
                choices=KINDS_OF_EXCIPIENTS.keys(),
                help='Kind of excipients to load (one of: %(choices)s)')
@manager.option('--check',
                action='store_true',
                default=False,
                help='Ignore existing excipients')
def load_excipients(kind, excipients=sys.stdin, check=False):
    """
    Expected headers for each kind (in no particular order):
        unresolved: name
        molecular: name, smiles, zinc_id, token
        non-excipient: name, smiles, zinc_id, token, reason

     * zinc_id can be 0 or more space-delimited entries
     * token can be empty (name will be converted to a token and used)
     * reason is a free-text explanation of why it should be excluded (usually a single word)
    :param kind: The excipient models to populate (non-excipient, molecular, unresolved)
    :param excipients: The source CSV file or stream to read from
    :param check: Check (and skip) excipients that have already been defined
    :return:
    """
    return actions.init_excipient_data(source=excipients,
                                       kind=kind,
                                       check=check,
                                       logger=current_app.logger)


@manager.option('url', nargs='?', default='http://zinc15.docking.org', help="ZINC API Base URL")
@manager.option('--ids', nargs='?', type=argparse.FileType('r'), default=None,
                help="An optional file containing ZINC IDs to update")
@manager.option('--no-wipe', dest='wipe', action='store_false', default=True,
                help="Append existing data instead of reloading")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def pull_zinc_data(url='http://zinc15.docking.org', ids=None, wipe=True, verbose=False):
    """
    pull zinc data from the given url http://zinc15.docking.org for the
    given set of zinc_ids in a file
    :param url: zinc database base url
    :param ids: a file containing ZINC IDs
    :param wipe:
    :param verbose:
    :return:
    """
    return actions.pull_zinc_data(zinc_api_base=url,
                                  ids_file=ids,
                                  verbose=verbose,
                                  wipe=wipe,
                                  logger=current_app.logger)


@manager.option('url', nargs='?', default='https://api.fda.gov', help="FDA API Base URL")
@manager.option('--wipe', dest='wipe', action='store_true', default=False,
                help="Append existing data instead of reloading")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def pull_brand_and_substance_data(url='https://api.fda.gov', wipe=True, verbose=False):
    """
    pull fda brand data and insert the data into the brand table of excipient database

    """
    return actions.pull_brand_and_substance_data(fda_api_base=url,
                                  verbose=verbose,
                                  wipe=wipe,
                                  logger=current_app.logger)


@manager.option('label', nargs='?', default='-', type=argparse.FileType('r'), help="FDA brand label file to load")
@manager.option('--wipe', action='store_true', default=False, help="remove all data from Substance, Brand, Brand_Excipient, Substance_Brand tables")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def parse_fda_label_data(label=sys.stdin, wipe=False, verbose=False):
    """
    Parse FDA drug label json file
    Expected fields: abbreviation, definition

    :param label: JSON file or stream to read function definition data from
    :param wipe: Will wipe all existing data first (not usually needed)
    :param verbose: Make lots of noise
    :return:
    """
    return actions.parse_fda_label_data(source=label,
                                       wipe=wipe,
                                       verbose=verbose,
                                       logger=current_app.logger)


@manager.option('status', nargs='?', default='-', type=argparse.FileType('r'), help="Orange book file, included is product nda_id, approvel date and status")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def parse_approval_date_and_status(status=sys.stdin, verbose=False):
    """
    Parse the products file from orange book.
    Expected fields: nda_id, approval_date, status

    :param excipients: CSV file or stream to read function definition data from
    :param verbose: Make lots of noise
    :return:
    """
    return actions.parse_approval_date_and_status(source=status,
                                       verbose=verbose,
                                       logger=current_app.logger)

@manager.option('status', nargs='?', default='-', type=argparse.FileType('r'), help="Orange book file, included is product nda_id, approvel date and status")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def check_orange_book(status=sys.stdin, verbose=False):
    """
    Check if there are some products in orange book that are not in openfda product file
    Expected fields: nda_id, approval_date, status

    :param excipients: CSV file or stream to read function definition data from
    :param verbose: Make lots of noise
    :return:
    """
    return actions.check_orange_book(source=status,
                                       verbose=verbose,
                                       logger=current_app.logger)

@manager.option('function', nargs='?', default='-', type=argparse.FileType('r'), help="Function definition file to load")
@manager.option('--wipe', action='store_true', default=False, help="Remove all existing function definitions")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def parse_function_definition(function=sys.stdin, wipe=False, verbose=False):
    """
    Parse the original function definition file
    Expected fields: abbreviation, definition

    :param excipients: CSV file or stream to read function definition data from
    :param wipe: Will wipe all existing data first (not usually needed)
    :param verbose: Make lots of noise
    :return:
    """
    return actions.parse_function_definition(source=function,
                                       wipe=wipe,
                                       verbose=verbose,
                                       logger=current_app.logger)


@manager.option('relation', nargs='?', default='-', type=argparse.FileType('r'), help="Food additives file to load")
@manager.option('--wipe', action='store_true', default=False, help="Remove all existing status definitions")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def load_function_and_status_relationship(relation=sys.stdin, wipe=False, verbose=False):
    """
    Parse the original function definition file
    Expected fields: abbreviation, definition

    :param excipients: CSV file or stream to read function definition data from
    :param wipe: Will wipe all existing data first (not usually needed)
    :param verbose: Make lots of noise
    :return:
    """
    return actions.load_function_and_status_relationship(source=relation,
                                       wipe=wipe,
                                       verbose=verbose,
                                       logger=current_app.logger)


@manager.option('relation', nargs='?', default='-', type=argparse.FileType('r'), help="Color additives file to load")
@manager.option('--wipe', action='store_true', default=False, help="Remove all existing status definitions")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def load_color_additives_relationship(relation=sys.stdin, wipe=False, verbose=False):
    """
    Parse the original function definition file
    Expected fields: abbreviation, definition

    :param excipients: CSV file or stream to read function definition data from
    :param wipe: Will wipe all existing data first (not usually needed)
    :param verbose: Make lots of noise
    :return:
    """
    return actions.load_color_additives_relationship(source=relation,
                                       wipe=wipe,
                                       verbose=verbose,
                                       logger=current_app.logger)


@manager.option('status', nargs='?', default='-', type=argparse.FileType('r'), help="Status definition file to load")
@manager.option('--wipe', action='store_true', default=False, help="Remove all existing status definitions")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def parse_status_definition(status=sys.stdin, wipe=False, verbose=False):
    """
    Parse the original status definition file
    Expected fields:

    :param excipients: CSV file or stream to read status definition data from
    :param wipe: Will wipe all existing data first (not usually needed)
    :param verbose: Make lots of noise
    :return:
    """
    return actions.parse_status_definition(source=status,
                                       wipe=wipe,
                                       verbose=verbose,
                                       logger=current_app.logger)


@manager.option('excipients', nargs='?', default='-', type=argparse.FileType('r'), help="Raw excipients file to annotate")
@manager.option('--wipe', action='store_true', default=False, help="Remove all existing annotations")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def annotate_excipients(excipients=sys.stdin, wipe=False, verbose=False):
    """
    Parse the original excipients data file to annotate loaded excipients
    Expected fields: name, route, form, cas, unii, potency_amount, potency_units

    :param excipients: CSV file or stream to read raw excipient data from (to annotate)
    :param wipe: Will wipe all existing data first (not usually needed)
    :param verbose: Make lots of noise
    :return:
    """
    return actions.annotate_excipients(source=excipients,
                                       wipe=wipe,
                                       verbose=verbose,
                                       logger=current_app.logger)


@manager.option('-o', '--output', type=argparse.FileType('w'), help="Output destination [default: stdout]")
@manager.option('--name', action="store_true", default=False, help="include only the excipient names")
def dump_excipients(output=sys.stdout, name=False):
    """
    Dump excipients to TSV file (note: this does NOT save all data in the database)
    :param output: File objec to write excipients to
    :return:
    """
    excipients = db.session.query(Excipient)\
                        .with_polymorphic([Excipient, MolecularExcipient, NonExcipient])\
                        .yield_per(100)
    records = actions.write_excipients_to_records(excipients, name)
    first = next(records, None)

    if first:
        print('\t'.join(first.keys()), file=output)
        for record in itertools.chain([first], records):
            print('\t'.join(record.values()), file=output)

@manager.option('-o', '--output', type=argparse.FileType('w'), help="Output destination [default: stdout]")
@manager.option('--name', action="store_true", default=False, help="include only the substances names")
def dump_substances(output=sys.stdout, name=False):
    """
    Dump excipients to TSV file (note: this does NOT save all data in the database)
    :param output: File objec to write excipients to
    :return:
    """
    substances = db.session.query(Substance).yield_per(100)
    records = actions.write_substances_to_records(substances, name)
    first = next(records, None)

    if first:
        print('\t'.join(first.keys()), file=output)
        for record in itertools.chain([first], records):
            print('\t'.join(record.values()), file=output)


@manager.option('url', nargs='?', default='http://zinc15.docking.org', help="ZINC API Base URL")
@manager.option('--wipe', dest='wipe', action='store_true', default=False,
                help="Append existing data instead of reloading")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def pull_substance_zincids(url='http://zinc15.docking.org', wipe=False, verbose=False):
    """
    pull zinc data for substances and insert the data into the substance table

    """
    return actions.pull_substance_zincids(zinc_api_base=url,
                                  verbose=verbose,
                                  wipe=wipe,
                                  logger=current_app.logger)

@manager.command
def format_casnumbers():

    return actions.format_casnumbers(logger=current_app.logger)


@manager.option('synonym', nargs='?', default='-', type=argparse.FileType('r'), help="UNII synonyms file to load")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def parse_synonym_names(synonym=sys.stdin, verbose=False):
    """
    Parse the original UNII synonyms file.
    https://fdasis.nlm.nih.gov/srs/jsp/srs/uniiListDownload.jsp
    Expected fields:

    :param excipients: CSV file or stream to read synonyms name data from
    :param verbose: Make lots of noise
    :return:
    """
    return actions.parse_synonym_names(source=synonym,
                                       verbose=verbose,
                                       logger=current_app.logger)


manager.add_command('server', Server(port=app.config.get('PORT', 8099), host='0.0.0.0'))
manager.add_command('shell', Shell(make_context=_make_context))
manager.add_command('manage-db', MigrateCommand)
