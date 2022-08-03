PORT = 8098
DEBUG = True

ASSETS_DEBUG = True  # Don't bundle/minify static assets

# Database Configuration
SQLALCHEMY_TRACK_MODIFICATIONS = False
# SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@phi/excipients'
# SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@phi/excipients_substances'
# SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@phi/new_excipients'

SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@mem2:5434/excipients'
# SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@localhost:5432/excipients'
# SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@localhost:7654/excipients'
SQLALCHEMY_ECHO = False

# Administrator Configuration { Username: (PASSWORD_HASH, EMAIL_ADDRESS), }
ADMINS = {
    'excipients': ('frodo', 'email@address.com'),
}

# Forms Configuration
WTF_CSRF_ENABLED = True
SECRET_KEY = 'eiGhohqu9ohGh2thaidapais0Oj5aiz9eivoeTiefe6teiz4Xez3paicooG2woh1'

# Display Configuration
MOLECULES_DISPLAY_IMAGE_SIZE = (300,300)
MOLECULES_DISPLAY_PER_PAGE = 36
MOLECULE_SEARCH_RESULT_LIMIT = None

ZINC_SIMILARITY_API_BASE = 'https://zinc15.ucsf.bkslab.org'
ZINC_SIMILARITY_SUBSET = 'for-sale'
ZINC_SIMILARITY_THRESHOLD = 70
ZINC_SIMILARITY_LIMIT = 4

FDA_API_BASE = 'https://api.fda.gov'
