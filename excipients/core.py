from __future__ import absolute_import

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_admin import Admin
from flask_login import LoginManager
import flask_excel as excel
from flask_assets import (
    Bundle,
    Environment,
)

from rdkit.RDLogger import logger, CRITICAL

from . import admin_auth

app = Flask(__name__, static_folder='static')
app.config.from_object('excipients.config')
app.config.from_pyfile('../excipients.cfg', silent=True)
app.config.from_pyfile('excipients.cfg', silent=True)
app.config.from_envvar('EXCIPIENTS_CONFIG', silent=True)

db = SQLAlchemy(app)
migrate = Migrate(app, db=db)
login = LoginManager(app)
login.user_loader(admin_auth.get_administrator)
admin = Admin(app, index_view=admin_auth.AuthenticatedAdminIndexView())
excel.init_excel(app)

assets = Environment(app)
assets.register("css_all", Bundle(
    "libs/bootstrap/dist/css/bootstrap.css",
    "libs/bootstrapxl.css",
    "css/style.css",
    'libs/font-awesome4/css/font-awesome.min.css',
    output="public/css/common.css"
))

assets.register("js_all", Bundle(
    "libs/jQuery/dist/jquery.js",
    "libs/jquery-migrate-1.2.1.js",
    "libs/bootstrap/dist/js/bootstrap.js",
    # "libs/typeahead.bundle.js",
    "libs/bootstrap-select/dist/js/bootstrap-select.js",
    "libs/bootstrap3-typeahead.js",
    "libs/jsme-20150528/jsme.nocache.js",
    "js/plugins.js",
    output="public/js/common.js"
))
