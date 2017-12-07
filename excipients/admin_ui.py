from __future__ import absolute_import

from flask import flash

from flask_admin.babel import lazy_gettext
from flask.ext.admin import actions
from flask.ext.admin.contrib.sqla import ModelView
from flask.ext import login
from flask.ext.admin.contrib.sqla import filters as sqla_filter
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
    ExcipientDosage,
    ExcipientFunction,
    RegulatoryStatus,
    Brand,
    Substance,
    )
from .helpers import image_url_for

KINDS_OF_EXCIPIENTS_FORM_CHOICES = [(key, key.title()) for key in KINDS_OF_EXCIPIENTS.keys()]

class KindFilterEqual(sqla_filter.FilterEqual):
    def __init__(self, column, name, options=None, data_type=None):
        super(KindFilterEqual, self).__init__(column, name,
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


class BaseExcipientViewMixin(object):
    FILTER_BY_KIND = KindFilterEqual(Excipient.kind, 'Kind')
    FILTER_BY_DEPRECATED = sqla_filter.BooleanEqualFilter(Excipient.deprecated, 'Deprecated')

    @actions.action('deprecate', 'Deprecate', 'Are you sure you want to deprecate the selected excipients?')
    def action_deprecate(self, deprecation_candidates):
        try:
            query = db.session.query(Excipient)
            query = query.filter(Excipient.excipient_id.in_(deprecation_candidates))
            updated = query.update({Excipient.deprecated: True},
                                   synchronize_session=False)
            db.session.commit()

            flash('Marked {:d} excipients as deprecated'.format(updated))
        except Exception as error:
            db.session.rollback()
            if not self.handle_view_error(error):
                raise


class AllExcipientView(BaseExcipientViewMixin, AuthenticatedModelView):
    column_list = ('excipient_id', 'kind', 'name', 'deprecated', 'added', 'functions')
    form_columns = ('name', 'token', 'kind', 'added', 'deprecated', 'synonym_entries')
    form_exclude_columns = ()  # Don't show report mappings

    column_searchable_list = ('kind', 'name', 'deprecated')
    column_filters = (BaseExcipientViewMixin.FILTER_BY_KIND,
                      BaseExcipientViewMixin.FILTER_BY_DEPRECATED)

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
        ExcipientDosage,
        ExcipientFunction,
    )


class SpecificExcipientView(BaseExcipientViewMixin, AuthenticatedModelView):
    column_list = ('excipient_id', 'name', 'added', 'deprecated', 'functions')
    form_columns = ('name', 'token', 'added', 'deprecated', 'synonym_entries')
    column_searchable_list = ('name', 'deprecated')
    form_exclude_columns = ()        # Don't show report mappings
    column_filters = (BaseExcipientViewMixin.FILTER_BY_DEPRECATED,)
    _inline_models = [
        ExcipientSynonym,
        ExcipientDosage,
        ExcipientFunction,
    ]

    @property
    def inline_models(self):
        if self.model == Excipient:
            return AllExcipientView.inline_models
        elif self.model == MolecularExcipient:
            return AllExcipientView.inline_models[1:]
        else:
            return AllExcipientView.inline_models[2:]

    def get_query(self):
        return self.session.query(self.model).filter(self.model.only_of_kind)

    def get_count_query(self):
        return self.get_query().from_self(func.count(literal_column('1')))


class MolecularExcipientView(SpecificExcipientView):
    column_list = SpecificExcipientView.column_list + ('structure', 'zinc_sub_ids')
    form_columns = SpecificExcipientView.form_columns + ('smiles', 'structure', 'zinc_sub_ids', 'zinc_cache')
    form_overrides = {
        'zinc_cache': fields.TextAreaField,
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



admin.add_view(AllExcipientView(Excipient, db.session, name='All Excipients', endpoint='all-excipients'))
admin.add_view(SpecificExcipientView(Excipient, db.session, name='Unresolved', endpoint='unresolved-excipients'))
admin.add_view(MolecularExcipientView(MolecularExcipient, db.session, name='Molecular', endpoint='molecular-excipients'))
admin.add_view(MolecularExcipientView(NonExcipient, db.session, name='Non-Excipients', endpoint='non-excipients'))
