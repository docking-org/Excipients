import os
from setuptools import (
    setup,
    find_packages,
)

import excipients

DEPENDENCIES_FILE = 'requirements.txt'
if os.path.exists(DEPENDENCIES_FILE):
    dependencies = [pkg for line in open(DEPENDENCIES_FILE) if not line.startswith('#')
                        for pkg in map(str.strip, line.split('#')) if pkg != '']
else:
    dependencies = [
        'wtforms',
        'sqlalchemy',
        'rdalchemy',
        'cssmin',
        'jsmin',
        'flask',
        'flask-admin',
        'flask-assets',
        'flask-excel',
        'flask-login',
        'flask-mail',
        'flask-sqlalchemy',
        'flask-script',
        'flask-wtf',
        'requests',
        'pillow',
        'cairocffi',
        'pyexcel',
        'pyexcel-ods',
        'pyexcel-xls',
    ]


setup(
    name=excipients.__package_name__,
    version=excipients.__version__,
    long_description=__doc__,
    packages=find_packages(
        exclude=(
            'contrib.*',
            'docs.*',
            'externals.*',
            'old.*',
            'scripts.*',
            'tests.*',
            'test_*',
        )
    ),
    scripts=(
        'manage-excipients.py',
    ),
    include_package_data=True,
    package_data={
        'static': ['excipients/static/*'],
        'templates': ['excipients/template/*'],
    },
    zip_safe=False,
    install_requires=dependencies,
    classifiers=[
        'Private :: Do Not Upload',
    ]
)
