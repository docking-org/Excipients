#!/usr/bin/env python
from __future__ import absolute_import

from excipients.manage import manager


@manager.command
def test():
    """Run the tests."""
    import pytest
    TEST_CMD = "py.test tests"
    exit_code = pytest.main(['tests', '--verbose'])
    return exit_code


if __name__ == '__main__':
    manager.run()
