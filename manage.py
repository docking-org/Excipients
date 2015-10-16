#!/usr/bin/env python
# -*- coding: utf-8 -*-

from __future__ import print_function
import argparse

import sys
from flask import current_app
from flask.ext.script import (
    Manager,
    Shell,
    Server,
)

from excipients import (
    actions,
    app,
    db,
    models,
)
from excipients.models import KINDS_OF_EXCIPIENTS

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
def test():
    """Run the tests."""
    import pytest
    exit_code = pytest.main(['tests', '--verbose'])
    return exit_code


@manager.command
def init_db(*args, **kwargs):
    actions.init_db()


@manager.option('-y', '--yes-really', help="'yes' for I'm sure I want to clear the database")
def wipe_all_data(*args, **kwargs):
    actions.wipe_all_data(*args, **kwargs)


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
    actions.init_excipient_data(source=excipients,
                                kind=kind,
                                check=check,
                                logger=current_app.logger)


@manager.option('url', nargs='?', default='http://zinc15.docking.org', help="ZINC API Base URL")
@manager.option('--verbose', action='store_true', default=False, help="Be noisy")
def pull_zinc_data(url='http://zinc15.docking.org', verbose=False):
    actions.pull_zinc_data(zinc_api_base=url,
                           verbose=verbose,
                           logger=current_app.logger)


manager.add_command('server', Server(port=app.config.get('PORT', 8099), host='0.0.0.0'))
manager.add_command('shell', Shell(make_context=_make_context))

if __name__ == '__main__':
    manager.run()
