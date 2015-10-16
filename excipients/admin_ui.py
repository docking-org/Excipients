from __future__ import absolute_import

from flask_admin.babel import lazy_gettext
from flask.ext.admin.contrib.sqla import ModelView
from flask.ext import login
from flask.ext.admin.contrib.sqla.filters import FilterEqual
from jinja2 import Markup
from sqlalchemy import func, literal_column
from wtforms import fields, ValidationError
from . import (
    admin,
    db,
)
from .models import (
    Excipient,
    MolecularExcipient,
    NonExcipient,
    ExcipientSynonym,
    MolecularExcipientDataOnly,
    NonExcipientDataOnly,
    KINDS_OF_EXCIPIENTS,
)
from .helpers import image_url_for

KINDS_OF_EXCIPIENTS_FORM_CHOICES = [(key, key.title()) for key in KINDS_OF_EXCIPIENTS.keys()]

class KindFilterEqual(FilterEqual):
    def __init__(self, column, name, options=None, data_type=None):
        super(FilterEqual, self).__init__(column,
                                          name,
                                          options=KINDS_OF_EXCIPIENTS_FORM_CHOICES,
                                          data_type=data_type)

# Require administrator access to admin forms (trivial but important)
class AuthenticatedModelView(ModelView):
    def is_accessible(self):
        return login.current_user.is_authenticated



def molecule_thumbnail(self, context, model, name):
    return Markup('<img src="{0}">'.format(image_url_for(model)))

def zinc_id_array(self, context, model, name):
    zinc_ids = getattr(model, name) or []
    links = ['<a target="_blank" href="http://zinc15.docking.org/substances/ZINC{0:d}/">ZINC{0}</a>'.format(z)
             for z in zinc_ids]
    html = ' '.join(links)
    return Markup(html)




class AllExcipientView(AuthenticatedModelView):
    column_list = ('excipient_id', 'kind', 'name', 'added')
    form_columns = ('name', 'token', 'kind', 'added', 'synonym_entries')
    form_exclude_columns = ()  # Don't show report mappings

    column_searchable_list = ('kind', 'name')
    column_filters = (KindFilterEqual(Excipient.kind, 'Kind'),)

    form_choices = {
        'kind': KINDS_OF_EXCIPIENTS_FORM_CHOICES,
    }

    inline_models = (
        (MolecularExcipientDataOnly, {
            'form_args': {
                'zinc_sub_ids': {
                    'coerce': lambda v: int(v.replace('ZINC', '').lstrip('0')),
                },
            },
            'form_columns': ('excipient_id', 'structure', 'zinc_sub_ids'),
            'form_overrides': {
                'structure': fields.StringField,
            },
            'form_extra_fields': {
                'smiles': fields.StringField,
            },
        }),
        (NonExcipientDataOnly, {
            'form_columns': ('excipient_id', 'reason',)
        }),
        ExcipientSynonym,
    )


class SpecificExcipientView(AuthenticatedModelView):
    column_list = ('excipient_id', 'name', 'added')
    form_columns = ('name', 'token', 'added', 'synonym_entries')
    column_searchable_list = ('name',)
    form_exclude_columns = ()        # Don't show report mappings
    inline_models = [
        ExcipientSynonym,
    ]

    def get_query(self):
        return self.session.query(self.model).filter(self.model.only_of_kind)

    def get_count_query(self):
        return self.get_query().from_self(func.count(literal_column('1')))


class MolecularExcipientView(SpecificExcipientView):
    column_list = SpecificExcipientView.column_list + ('structure', 'zinc_sub_ids')
    form_columns = SpecificExcipientView.form_columns + ('smiles', 'structure', 'zinc_sub_ids', 'zinc_cache')
    form_overrides = {
        'zinc_cahce': fields.TextAreaField,
    }  # Structure should be input as SMILES
    column_formatters = {
        'structure': molecule_thumbnail,
        'zinc_sub_ids': zinc_id_array,
    }
    form_extra_fields = {
        'smiles': fields.StringField(),
        'inchikey': fields.StringField(),
    }
    form_args = {
        'zinc_sub_ids': {
            'coerce': lambda v: int(v.replace('ZINC', '').lstrip('0'))
        },
    }



# class SynonymView(AuthenticatedModelView):
#     column_list = ('synonym_id', 'excipient_fk', 'kind', 'value')
#     form_columns = ('excipient', 'kind', 'value')


admin.add_view(AllExcipientView(Excipient, db.session,
                                 name='All Excipients',
                                 endpoint='all-excipients'))
admin.add_view(SpecificExcipientView(Excipient, db.session,
                                     name='Unresolved',
                                     endpoint='unresolved-excipients'))
admin.add_view(MolecularExcipientView(MolecularExcipient, db.session,
                                      name='Molecular',
                                      endpoint='molecular-excipients'))
admin.add_view(MolecularExcipientView(NonExcipient, db.session,
                                      name='Non-Excipients',
                                      endpoint='non-excipients'))
