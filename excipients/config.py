PORT = 8099
DEBUG = True

# Database Configuration
SQLALCHEMY_DATABASE_URI = 'postgresql+psycopg2://excipients:excipients@localhost/excipients'
SQLALCHEMY_ECHO = True

# Administrator Configuration { Username: (PASSWORD_HASH, EMAIL_ADDRESS), }
ADMINS = {
    'excipients': ('frodo', 'email@address.com'),
}

# Forms Configuration
WTF_CSRF_ENABLED = True
SECRET_KEY = 'Shhh! This is a super secret key'

DOI_URL_TPL = u"http://dx.doi.org/{0.doi}"

# Display Configuration
MOLECULES_DISPLAY_IMAGE_SIZE = (300,300)
MOLECULES_DISPLAY_PER_PAGE = 30
MOLECULE_SEARCH_RESULT_LIMIT = None