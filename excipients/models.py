from __future__ import absolute_import
from collections import (
    namedtuple,
    OrderedDict,
)
import os
import itertools
import operator
import datetime as dt
import logging
from decimal import Decimal
import requests
from requests import HTTPError
from flask import current_app
from sqlalchemy import (
    Boolean,
    Text,
    cast,
    Column,
    Date,
    DateTime,
    extract,
    ForeignKey,
    func,
    Index,
    Integer,
    String,
    text,
    literal,
    and_,
    Numeric,
    Enum,
    join)
from sqlalchemy.dialects.postgresql import (
    ARRAY,
    JSONB,
)

from sqlalchemy.ext.associationproxy import association_proxy
from sqlalchemy.ext.declarative import declared_attr
from sqlalchemy.ext.hybrid import hybrid_property
from rdalchemy import Mol
from sqlalchemy.orm import (
    foreign,
    column_property,
)
from sqlalchemy.schema import (
    PrimaryKeyConstraint
)

from werkzeug.utils import cached_property

from . import db


DEFAULT_FDA_DRUG_PATH = '/drug/label.json'
DEFAULT_ZINC_SUBSTANCE_PATH = 'substances/subsets/all.json'
DEFAULT_ZINC_FIELDS = [
    'sub_id',  # Removed at loading
    'zinc_id', 'smiles',
    'purchasability', 'reactivity',
    'rings', 'catitems',
    'trials', 'references',
    'genes', 'atc_codes'
]

DOSAGE_UNITS = [
    '%',
    'GM',
    'MG',
    'ML',
    'NA',
    '%V/V',
    '%W/V',
    '%W/W',
    'PotencyUnit',
]


SYNONYM_KINDS = [
    'UNKNOWN',
    'CAS',
    'UNII',
    'WHO',
    'TRADE',
    'COMPOUND',
    'NAME'
]


ZincSubstanceData = namedtuple('ZincSubstanceData',
                               ('zinc_id', 'smiles', 'purchasability', 'reactivity'))
ExcipientZincData = namedtuple('ExcipientZincData',
                               ('substances', 'rings', 'catitems', 'trials', 'references', 'genes', 'atc_codes'))


# Import Flask-SQLAlchemy objects
Model = db.Model
backref = db.backref
relationship = db.relationship


class RegisterDict(OrderedDict):
    def register(self, name=None):
        def wrapper(wrapped):
            use_name = name or getattr(wrapped, '__register_as__')
            self[use_name] = wrapped
            return wrapped
        return wrapper


KINDS_OF_EXCIPIENTS = RegisterDict()


def ExtensibleTableMixin(object):
    # To share some functionality across many classes, such as a set of common columns,
    #    some common table options, or other mapped properties, we create a Mixin class.
    #    From this and primary base class will be inherited.

    # declared_attr decorator is provided so that patterns common
    # to many classes can be defined as callables
    @declared_attr
    def __tablename__(cls):
        return getattr(cls, '__real_tablename__', cls.__name__.lower())

    @declared_attr
    def __table_args__(cls):
        args_list = []
        args_dict = {}

        arg_sources = []

        for base in cls.__bases__:
            #if not isinstance(base, ExtensibleTableMixin) and hasattr(base, '__table_args__'):
            #    arg_sources.append(getattr(base, '__table_args__'))
            if hasattr(base, '__extra_table_args__'):
                arg_sources.append(getattr(base, '__extra_table_args__', ()))
        if hasattr(cls, '__extra_table_args'):
            arg_sources.append(getattr(cls, '__extra_table_args__', ()))
        if hasattr(cls, '__final_table_args__'):
            arg_sources.append(getattr(cls, '__final_table_args__', ()))

        arg_sources = [arg_source for arg_source in arg_sources if arg_source]

        for base_args in arg_sources:
            if isinstance(base_args, dict):
                args_dict.update(base_args)
            elif isinstance(base_args, (list, tuple)):
                if isinstance(base_args[-1], dict):
                    args_dict.update(base_args[-1])
                    args_list.extend(base_args[:-1])
                else:
                    args_list.extend(base_args)
            else:
                raise ValueError("Invalid __table_args__ type: {!r}".format(type(base_args)))


class MoleculeMixin(object):
    NAME_ATTRIBUTE = None
    FINGERPRINT_ATTRIBUTE = 'rdkit_fp'

    structure = Column('smiles', Mol, nullable=False)

    @staticmethod
    def __molecular_table_args__(cls):
        return (
            # Create a GIST index for the RDKit chemical structure (sub/super structure)
            Index('ix_{}_structure'.format(cls.__tablename__),
                  cls.structure,
                  postgresql_using='gist'),
            # Create an index on the fingerprint function, instead of explicitly
            # storing fingerprints
            Index('ix_{}_fp_fn'.format(cls.__tablename__),
                  cls.structure.rdkit_fp,
                  postgresql_using='gist'),
            # Store a functional index of the InChI key as a unique constraint for molecules since RDKit's mol object
            # does not enforce uniqueness with stereochemistry
            Index('ix_{}_inchikey_fn'.format(cls.__tablename__),
                  cls.structure.inchikey),
        )

    def __init__(self, **kwargs):
        if 'smiles' in kwargs:
            if 'structure' in kwargs:
                raise ValueError("Cannot create {!r} with 'smiles' and 'structure' arguments".format(type(self)))
            kwargs['structure'] = kwargs.pop('smiles')
        if 'structure' in kwargs:
            kwargs['structure'] = coerse_to_mol(kwargs['structure'])
        super(MoleculeMixin, self).__init__(**kwargs)

    def _normalize_kwargs_structure(self, kwargs):
        raw_structure = kwargs.pop('smiles', kwargs.get('structure'))
        if raw_structure is not None:
            kwargs['structure'] = coerse_to_mol(raw_structure)
        return kwargs

    def smiles_line(self, name=None, delimiter=' '):
        if name is None and self.NAME_ATTRIBUTE:
            name = getattr(self, self.NAME_ATTRIBUTE)
        return u"{0}{1}{2}".format(self.smiles, delimiter, name).strip()

    @classmethod
    def get_fingerprint(cls, obj):
        return getattr(obj, cls.FINGERPRINT_ATTRIBUTE)

    @classmethod
    def get_element(cls, obj):
        return cls.structure.type.bind_expression(obj)

    @declared_attr
    def mwt(cls_):
        # The hybrid provides for an expression that works at both
        # the Python level as well as at the SQL expression level.

        @hybrid_property
        def mwt(self):
            return self.structure.mwt

        @mwt.comparator
        def mwt(cls):
            return cls.structure.mwt

        return mwt

    @declared_attr
    def num_heavy_atoms(cls_):
        @hybrid_property
        def num_heavy_atoms(self):
            return self.structure.num_heavy_atoms

        @num_heavy_atoms.comparator
        def num_heavy_atoms(cls):
            return cls.structure.num_heavy_atoms

        return num_heavy_atoms

    @hybrid_property
    def logp(self):
        return self.structure.logp

    @logp.comparator
    def logp(cls):
        return cls.structure.logp

    @declared_attr
    def smiles(cls_):
        @hybrid_property
        def smiles(self):
            return self.structure.as_smiles

        # hybrid property setter
        @smiles.setter
        def smiles(self, value):
            self.structure = coerse_to_mol(value)

        @smiles.comparator
        def smiles(cls):
            return cls.structure

        return smiles

    @hybrid_property
    def mol(self):
        mol = self.structure.as_mol
        if self.NAME_ATTRIBUTE:
            name = str(getattr(self, self.NAME_ATTRIBUTE))
            mol.SetProp('_Name', name)
        return mol

    @mol.comparator
    def mol(cls):
        return cls.strucutre

    @hybrid_property
    def inchi(self):
        return self.structure.as_inchi

    @inchi.comparator
    def inchi(cls):
        return cls.structure.inchi.collate('ASCII')

    @declared_attr
    def inchikey(cls_):
        @hybrid_property
        def inchikey(self):
            return self.structure.as_inchikey

        @inchikey.comparator
        def inchikey(cls):
            return cls.structure.inchikey.collate('C')

        return inchikey

    @declared_attr
    def fp(cls_):
        @hybrid_property
        def fp(self):
            return self.get_fingerprint(self.structure)

        @hybrid_property
        def fp(cls):
            return cls.get_fingerprint(cls.structure)

        return fp


class RegulatoryStatus(Model):
    __tablename__ = 'status'

    status_id = Column('status_id', Integer, primary_key=True)
    status_type = Column('status_type', String(), index=True, nullable=False, unique=True)
    status_comment = Column('status_comment', String(), nullable=False)


    def __str__(self):
        return self.status_type


excipient_function_association = db.Table('excipient_function',
                                          db.Column('excipient_id', ForeignKey('excipient.excipient_id'), nullable=False),
                                          db.Column('function_id', ForeignKey('function.function_id'), nullable=False),
                                          db.PrimaryKeyConstraint('excipient_id', 'function_id'))


class ExcipientFunction(Model):
    __tablename__ = 'function'

    function_id = Column('function_id', Integer, primary_key=True)
    function_type = Column('function_type', String(), index=True, nullable=False, unique=True)
    function_comment = Column('function_comment', String(), nullable=False)
    excipients=relationship('Excipient', secondary=excipient_function_association, backref='functions')

    def __str__(self):
        return self.function_type



class Excipient(Model):
    __tablename__ = 'excipient'
    __register_as__ = 'unresolved'

    excipient_id = Column('excipient_id', Integer, primary_key=True)
    kind = Column(String(13))
    token = Column('token', String(100), nullable=False, unique=True, index=True)
    name = Column('name', String, nullable=False, unique=True, index=True)
    added = Column('added', DateTime, default=dt.datetime.now, server_default=text('NOW()'), nullable=False)
    deprecated = Column('deprecated', Boolean, default=False, server_default=text('false'), nullable=False)
    raw_data = Column('raw_data', JSONB, nullable=True, default=[], server_default=literal('[]'))
    status_fk = Column('status_fk', ForeignKey(RegulatoryStatus.status_id), index=True, nullable=True)

    _lower_name = column_property(func.replace(func.lower(cast(name, Text)), ' ', '+'))
    # the assocation_proxy is applied to the Excipient class to produce a view of the synonym_entries relationship,
    # which only exposes the string value of .value associated with each ExcipientSynonym object
    synonyms = association_proxy('synonym_entries', 'value')

    #  A lambda used for late bound, which will be evaluated after all mappers have been configured
    molecular_excipient_data = relationship(lambda: MolecularExcipientDataOnly,
                                            primaryjoin=lambda: Excipient.excipient_id
                                                                    == MolecularExcipientDataOnly.excipient_id,
                                            remote_side=lambda: MolecularExcipientDataOnly.excipient_id,
                                            single_parent=True,
                                            passive_deletes=True,
                                            backref=backref('base_excipient_data',
                                                            remote_side=excipient_id,
                                                            single_parent=True))


    non_excipient_data = relationship(lambda: NonExcipientDataOnly,
                                      primaryjoin=lambda: Excipient.excipient_id\
                                                            == foreign(NonExcipientDataOnly.excipient_id),
                                      remote_side=lambda: NonExcipientDataOnly.excipient_id,
                                      single_parent=True,
                                      passive_deletes=True,
                                      backref=backref('base_excipient_data',
                                                      remote_side=excipient_id,
                                                      single_parent=True))



    status = relationship(RegulatoryStatus,
                          primaryjoin=RegulatoryStatus.status_id == status_fk,
                          uselist=True,
                          backref=backref('excipients',
                                          uselist=True,
                                          cascade="save-update, merge, delete, delete-orphan"
                          ))


    __table_args__ = (
        Index('ix_excipient_name_text',
              func.to_tsvector('english', name),
              postgresql_using='gist'),
    )
    # mapper configurition in an inheritance relationship
    # 'polymorphic_on': defines
    # 'with_polymorphic'='*': joins to all subclass tables
    __mapper_args__ = {
        'polymorphic_on': kind,
        'polymorphic_identity': __register_as__,
        'with_polymorphic': '*'
    }


    # in-Python instance level
    @hybrid_property
    def only_of_kind(self):
        return self.kind

    # hybrid_property.expression() separates the SQL expression and Python expression
    @only_of_kind.expression

    def only_of_kind(cls):
        return Excipient.kind == cls.__register_as__

    def __init__(self, **kwargs):
        if 'token' not in kwargs and 'name' in kwargs:
            kwargs['token'] = self.string_to_token(kwargs['name'])
        if 'token' in kwargs:
            kwargs['token'] = kwargs['token'][:100]
        super(Excipient, self).__init__(**kwargs)

    @staticmethod
    def string_to_token(token):
        token = token.lower()
        token = token.replace(' ', '_').replace('/', '_')
        token = ''.join(c for c in token if c.isalnum() or c in ('_', '-', '.'))
        return token

    def __str__(self):
        return self.name

    def __repr__(self):
        return "<Excipient(excipient_id={0.excipient_id!r}, kind={0.kind!r}, name={0.name!r})>".format(self)


class MolecularExcipient(MoleculeMixin, Excipient):
    __tablename__ = 'mol_excipient'
    __register_as__ = 'molecular'

    excipient_id = Column('excipient_id', ForeignKey(Excipient.excipient_id), primary_key=True)
    structure =  Column('smiles', Mol, nullable=False)
    zinc_sub_ids = Column('zinc_sub_ids', ARRAY(Integer), nullable=True, default=None)
    zinc_cache = Column('zinc_cache', JSONB, nullable=True, default=None)

    # read-only attribute
    @property
    def zinc_substance_data(self):
        if not self.zinc_sub_ids or len(self.zinc_sub_ids) == 0:
            return []
        elif self.zinc_cache is None:
            data, download = load_substance_data_from_zinc(self.zinc_sub_ids)
            if data:
                self.zinc_cache = data
            else:
                return []
        return self.zinc_cache

    # cached_property decorator caches the result of a property call.
    # The cached result will persist as long a the instance does.
    @cached_property
    def zinc_data(self):
        field_data = {k: [] for k in ExcipientZincData._fields}
        for data in self.zinc_substance_data:
            substance_data = {}
            for key, value in data.items():
                if key in ZincSubstanceData._fields:
                    substance_data[key] = value
                elif key in ExcipientZincData._fields:
                    field_data.setdefault(key, []).extend(value)
            field_data.setdefault('substances', []).append(ZincSubstanceData(**substance_data))

        excipient_data = ExcipientZincData(**field_data)
        return excipient_data

    @property
    def zinc_ids(self):
        return ['ZINC{:d}'.format(sub_id) for sub_id in self.zinc_sub_ids]

    @property
    def substances(self):
        return self.zinc_data.substances

    @property
    def rings(self):
        return self.zinc_data.rings

    @property
    def genes(self):
        return self.zinc_data.genes

    @property
    def trials(self):
        return self.zinc_data.trials

    @property
    def references(self):
        return self.zinc_data.references

    @property
    def catitems(self):
        return self.zinc_data.catitems

    @property
    def atc_codes(self):
        return self.zinc_data.atc_codes

    @property
    def catalogs(self):
        catalog_key = operator.itemgetter('catalog_short_name')
        cat_items = sorted(self.catitems, key=catalog_key)
        grouper = itertools.groupby(cat_items, key=catalog_key)
        catalogs = {}
        for catalog_name, catalog_items in grouper:
            catalogs.setdefault(catalog_name, []).extend(catalog_items)
        return catalogs

    @declared_attr
    def __table_args__(cls):
        return MoleculeMixin.__molecular_table_args__(cls) + (
            Index('ix_molecular_excipient_zinc_sub_ids', cls.zinc_sub_ids, postgresql_using='gist',
                  postgresql_ops={cls.zinc_sub_ids.key: 'gist__int_ops'}),
            Index('ix_molecular_excipient_zinc_cache', cls.zinc_cache, postgresql_using='gin'),
        )

    __mapper_args__ = {
        'polymorphic_identity': __register_as__,
    }


class NonExcipient(MolecularExcipient):
    __tablename__ = 'non_excipient'
    __register_as__ = 'non-excipient'

    excipient_id = Column('excipient_id', ForeignKey(MolecularExcipient.excipient_id), primary_key=True)
    reason = Column('reason', String, nullable=False, index=True)

    __table_args__ = ()

    __mapper_args__ = {
        'polymorphic_identity': __register_as__,
    }


class MolecularExcipientDataOnly(MoleculeMixin, Model):
    __table__ = MolecularExcipient.__table__

    excipient_id = __table__.c.excipient_id
    structure = __table__.c.smiles
    zinc_sub_ids = __table__.c.zinc_sub_ids
    zinc_cache = __table__.c.zinc_cache

    def __str__(self):
        return self.smiles

    def __repr__(self):
        return 'MolecularExcipientDataOnly(excipient_id={0.excipient_id!r}, structure={0.structure!r},'\
               ' zinc_sub_ids={0.zinc_sub_ids!r})'.format(self)


class NonExcipientDataOnly(Model):
    __table__ = NonExcipient.__table__

    excipient_id = __table__.c.excipient_id
    reason = __table__.c.reason

    def __str__(self):
        return self.reason

    def __repr__(self):
        return 'NonExcipientDataOnly(excipient_id={0.excipient_id!r}, reason={0.reason!r})'.format(self)


KINDS_OF_EXCIPIENTS.update({
    Excipient.__register_as__: Excipient,
    MolecularExcipient.__register_as__: MolecularExcipient,
    NonExcipient.__register_as__: NonExcipient,
})


class ExcipientDosage(Model):
    __tablename__ = 'dosage'

    dosage_id = Column('dosage_id', Integer, primary_key=True)
    excipient_fk = Column('excipient_fk', ForeignKey(Excipient.excipient_id), index=True, nullable=False)
    route = Column('route', String(75), index=True, nullable=False)  # Longest seen is 53 Characters
    form = Column('form', String(), nullable=False)
    potency_amount = Column('potency_amount', Numeric(12, 7), nullable=True)
    potency_units = Column('potency_units', Enum(*DOSAGE_UNITS, name='dosage_units'), nullable=True)

    __table_args = (
        Index('ix_dosage_form_ts', func.to_tsvector('english', form), postgresql_using='gist'),
    )

    __table_args = (
        Index('ix_dosage_route_ts', func.to_tsvector('english', route), postgresql_using='gist'),
    )

    excipient = relationship(Excipient,
                             primaryjoin=Excipient.excipient_id == excipient_fk,
                             uselist=False,
                             backref=backref('dosages',
                                             uselist=True,
                                             cascade="save-update, merge, delete, delete-orphan"))

    @property
    def pretty_potency_amount(self):
        return str(self.potency_amount).rstrip('0').rstrip('.')

    def __eq__(self, other):
        check_attrs = ()

        if getattr(self, 'dosage_id', None) and getattr(other, 'dosage_id', None):
            check_attrs += ('dosage_id',)
        if getattr(self, 'excipient_fk', None)  and getattr(other, 'excipient_fk', None):
            check_attrs += ('excipient_fk',)
        check_attrs += ('route', 'form', 'potency_amount', 'potency_units')

        return all(getattr(self, attr) == getattr(other, attr) for attr in check_attrs)

    def __str__(self):
        return self.reason

    def __repr__(self):
        return 'ExcipientDosage(dosage_id={0.dosage_id!r}, excipient_fk={0.excipient_fk!r},'\
               ' route={0.route!r}, form={0.form!r})'.format(self)


class Brand(Model):
    __tablename__ = 'brand'

    brand_id = Column('brand_id', Integer, primary_key=True)
    spl_id = Column('spl_id', String(), unique=True, nullable=True)
    effective_time=Column('effective_time', String(), nullable=True)
    name = Column('name', String(), index=False, nullable=False)
    token = Column('token', String(), index=True, nullable=False)
    route = Column('route', String(), nullable=True)
    manufacturer = Column('manufacturer', String(), nullable=True)
    indications = Column('indications', String(), nullable=True)

    _lower_name = column_property(func.replace(func.lower(cast(name, Text)), ' ', '+'))

    excipients = relationship(Excipient,
                          secondary=lambda: BrandExcipientMap.__table__,
                          primaryjoin=lambda: Brand.brand_id == BrandExcipientMap.brand_fk,
                          secondaryjoin=lambda: BrandExcipientMap.excipient_fk == Excipient.excipient_id,
                          viewonly=True,
                          uselist=True,
                          innerjoin=True,
                          lazy='dynamic',
                          backref=backref('brands',
                                          viewonly=True,
                                          uselist=True,
                                          innerjoin=True,
                                          lazy='dynamic',
                                          order_by=(name)
                                          ))


    __table_args__ = (
        Index('ix_brand_name_text', func.to_tsvector('english', name), postgresql_using='gist'),
    )


    def __str__(self):
        return self.brand_name

    @staticmethod
    def string_to_token(token):
        token = token.lower()
        token = token.replace(' ', '_').replace('/', '_')
        token = ''.join(c for c in token if c.isalnum() or c in ('_', '-', '.'))
        return token

class BrandExcipientMap(Model):
    __tablename__='brand_excipient'
    brand_fk = Column('brand_id', ForeignKey(Brand.brand_id), nullable=False, index=True)
    excipient_fk = Column('excipient_id', ForeignKey(Excipient.excipient_id), nullable=False, index=True)

    __table_args__= (PrimaryKeyConstraint(brand_fk, excipient_fk),)


    excipient = relationship(Excipient,
                             primaryjoin=Excipient.excipient_id == excipient_fk,
                             viewonly=True,
                             uselist=False,
                             innerjoin=True)


    brand = relationship(Brand,
                             primaryjoin=Brand.brand_id == brand_fk,
                             viewonly=True,
                             uselist=False,
                             innerjoin=True)

    def __repr__(self):
        return "<BrandExcipientMap excipient_fk={0.excipient_fk!r}, brand_fk={0.brand_fk!r}>".format(self)


class Substance(MoleculeMixin, Model):
    __tablename__ = 'substance'

    substance_id = Column('substance_id', Integer, primary_key=True)
    name = Column('name', String(), index=True, nullable=False)
    token = Column('token', String(), index=True, nullable=False)
    structure = Column('smiles', Mol, nullable=True, default=None)
    zincids = Column('zincids', Integer, nullable=True, default=None)

    brands = relationship(Brand,
                          secondary=lambda: SubstanceBrandMap.__table__,
                          primaryjoin=lambda: Substance.substance_id == SubstanceBrandMap.substance_fk,
                          secondaryjoin=lambda: SubstanceBrandMap.brand_fk == Brand.brand_id,
                          viewonly=True,
                          uselist=True,
                          innerjoin=True,
                          lazy='dynamic',
                          backref=backref('substances',
                                          viewonly=True,
                                          uselist=True,
                                          innerjoin=True,
                                          lazy='dynamic',
                                          order_by=(name)
                          ))

    excipients = relationship(Excipient,
                                  secondary=lambda: join(BrandExcipientMap, SubstanceBrandMap,
                                                         BrandExcipientMap.brand_fk == SubstanceBrandMap.brand_fk),
                                  primaryjoin=lambda: and_(SubstanceBrandMap.substance_fk == Substance.substance_id,
                                                           SubstanceBrandMap.brand_fk == BrandExcipientMap.brand_fk),
                                  secondaryjoin=lambda: BrandExcipientMap.excipient_fk == Excipient.excipient_id,
                                  viewonly=True,
                                  uselist=True,
                                  innerjoin=True,
                                  lazy='dynamic',
                                  backref=backref('substances',
                                                  viewonly=True,
                                                  uselist=True,
                                                  innerjoin=True,
                                                  lazy='dynamic')
                                  )

    _lower_name = column_property(func.replace(func.lower(cast(name, Text)), ' ', '+'))

    def __str__(self):
        return self.name

    @staticmethod
    def string_to_token(token):
        token = token.lower()
        token = token.replace(' ', '_').replace('/', '_')
        token = ''.join(c for c in token if c.isalnum() or c in ('_', '-', '.'))
        return token

    __table_args__ = (
        Index('ix_substance_name_text', func.to_tsvector('english', name), postgresql_using='gist'),
    )


class SubstanceBrandMap(Model):
    __tablename__='substance_brand'

    substance_fk = Column('substance_id', ForeignKey(Substance.substance_id), nullable=False, index=True)
    brand_fk = Column('brand_id', ForeignKey(Brand.brand_id), nullable=False, index=True)

    __table_args__= (PrimaryKeyConstraint(substance_fk, brand_fk), )

    substance = relationship(Substance,
                             primaryjoin=Substance.substance_id == substance_fk,
                             viewonly=True,
                             uselist=False,
                             innerjoin=True)

    brand = relationship(Brand,
                             primaryjoin=Brand.brand_id == brand_fk,
                             viewonly=True,
                             uselist=False,
                             innerjoin=True)

    def __repr__(self):
        return "<SubstanceBrandMap substance_fk={0.substance_fk!r}, brand_fk={0.brand_fk!r}>".format(self)


class ExcipientSynonym(Model):
    __tablename__ = 'synonym'
    __default_ordering__ = 'excipient_fk', 'kind', 'value'

    synonym_id = Column('synonym_id', Integer, primary_key=True)
    excipient_fk = Column('excipient_fk', ForeignKey(Excipient.excipient_id), index=True, nullable=False)
    kind = Column('kind', Enum(*SYNONYM_KINDS, name='synonym_kinds'), index=True, nullable=False, default='UNKNOWN')
    value = Column('value', String(), index=True, nullable=False)

    _lower_name = column_property(func.lower(cast(value, Text)))


    __table_args__ = (
        Index('ix_synonym_value_ts', func.to_tsvector('english', value), postgresql_using='gist'),
    )

    excipient = relationship(Excipient,
                             primaryjoin=excipient_fk == Excipient.excipient_id,
                             uselist=False,
                             backref=backref('synonym_entries',
                                             uselist=True,
                                             cascade="save-update, merge, delete, delete-orphan"))

    def __eq__(self, other):
        check_attrs = ()

        if getattr(self, 'synonym_id', None) and getattr(other, 'synonym_id', None):
            check_attrs += ('synonym_id',)
        if getattr(self, 'excipient_fk', None) and getattr(other, 'excipient_fk', None):
            check_attrs += ('excipient_fk',)
        check_attrs += ('kind', 'kind')

        return all(getattr(self, attr) == getattr(other, attr) for attr in check_attrs)

    def __str__(self):
        return self.value

    def __repr__(self):
        return 'ExcipientSynonym(synonym_id={0.synonym_id!r}, excipient_fk={0.excipient_fk!r},'\
               ' kind={0.kind!r}, value={0.value!r})'.format(self)


def coerse_to_mol(data, template=MoleculeMixin.structure):
    """ Cast input to Mol element of same type as Aggregator.structure """
    return template.type.bind_expression(data)


def load_substance_data_from_zinc(zinc_ids,
                                  zinc_api_base=None,
                                  zinc_path=DEFAULT_ZINC_SUBSTANCE_PATH,
                                  zinc_fields=DEFAULT_ZINC_FIELDS):
    zinc_api_base = zinc_api_base or current_app.config.get('ZINC_SIMILARITY_API_BASE', 'http://zinc15.docking.org')
    zinc_url = os.path.join(zinc_api_base, zinc_path)

    zinc_response = requests.get(zinc_url,
                                 headers={
                                     'Accept': 'application/json',
                                 },
                                 params={
                                     'output_fields': zinc_fields,
                                     'zinc_id-in': zinc_ids
                                 })
    try:
        zinc_data = zinc_response.json()
    except ValueError:
        zinc_data = None
    return zinc_data, zinc_response


def load_zincids_for_substances(substance_names=None,
                                      zinc_api_base=None,
                                      zinc_path=DEFAULT_ZINC_SUBSTANCE_PATH
                                      ):


    zinc_api_base = zinc_api_base or current_app.config.get('ZINC_SIMILARITY_API_BASE', 'http://zinc15.docking.org')
    zinc_url = os.path.join(zinc_api_base, zinc_path)
    zinc_fields = ['names', 'sub_id', 'smiles']
    print(zinc_url)

    zinc_response = requests.get(zinc_url,
                                 headers={
                                     'Accept': 'application/json',
                                 },
                                 params={
                                     'output_fields': zinc_fields,
                                     'names-in': substance_names
                                 })
    try:
        zinc_data = zinc_response.json()
    except ValueError:
        zinc_data = None
    return zinc_data, zinc_response


def populate_brand_and_substance_table(fda_json_data, logger=logging):

    fda_results = fda_json_data['results']

    count_brand = 0
    count_substance = 0
    count_substance_brand = 0
    count_brand_excipient = 0
    output_file = '/home/enkhjargal/PycharmProjects/Excipients/data/missing_excipients'

    for index, result in enumerate(fda_results):
        brand_name = generic_name = route = manufacturer = substance_names = excipient_names = purpose = indications = effective_time = None

        if result['openfda']:
            if result.get('effective_time', None):
                effective_time = result['effective_time'].encode('utf-8')
                effective_time='{}-{}-{}'.format(effective_time[0:4], effective_time[4:6], effective_time[6:8])
            if result.get('inactive_ingredient', None):
                excipient_names = result.get('inactive_ingredient', None)[0]
            if result.get('purpose', None):
                purpose = result['purpose'][0].encode('utf-8').strip().lower()
            if result.get('indications_and_usage', None):
                indications = result['indications_and_usage'][0].encode('utf-8').strip().lower()
            if result['openfda'].get('spl_id', None):
                spl_id = result['openfda'].get('spl_id', None)[0].encode('utf-8').strip()
            if result['openfda'].get('substance_name', None):
                substance_names = result['openfda'].get('substance_name', None)
            if result['openfda'].get('route', None):
                route = result['openfda'].get('route', None)[0].encode('utf-8').strip().upper()
            if result['openfda'].get('generic_name', None):
                generic_name = result['openfda'].get('generic_name', None)[0].encode('utf-8').strip().upper()
            if result['openfda'].get('brand_name', None):
                brand_name = result['openfda'].get('brand_name', None)[0].encode('utf-8').strip().lower()
            if result['openfda'].get('manufacturer_name', None):
                manufacturer = result['openfda'].get('manufacturer_name', None)[0].encode('utf-8').strip().lower()
            if result.get('description', None):
                description = result.get('description', None)[0]
            if purpose:
                indications=purpose

            # brand=None
            # excipient=None
            # substance=None

            if brand_name:
                if spl_id:
                    brand_token = string_to_token(brand_name)
                    brand_existing = db.session.query(Brand).filter(Brand.spl_id == spl_id).first()
                if brand_existing is None:
                    brand = Brand(effective_time=effective_time,
                                  name=brand_name,
                                  token=brand_token,
                                  route=route,
                                  manufacturer=manufacturer,
                                  indications=indications,
                                  spl_id=spl_id)

                    logger.debug("New Brand entry with {}".format(brand.name))
                    count_brand += 1
                    db.session.add(brand)
                else:
                    brand = brand_existing
                    logger.debug("Brand {} exists. No need to create a new entry".format(brand.name))

                if excipient_names:
                    if len(excipient_names.lower().split('ingredients')) >=2 :
                        parts=excipient_names.lower().split('ingredients')[1]
                    elif len(excipient_names.lower().split('ingredient')) >=2 :
                        parts=excipient_names.lower().split('ingredient')[1]
                    elif len(excipient_names.split(':')) >=2 :
                        parts=excipient_names.split(':')[1]
                    else:
                        parts=excipient_names

                    tokens=parts.split(',')

                    for token in tokens:
                        token_list = []
                        excipient_token = string_to_lower(token)
                        token_list.append(excipient_token)
                        token_list.append(excipient_token+'s')
                        # excipient_existing = db.session.query(Excipient).filter(Excipient.token.in_(token_list)).first()
                        synonym_existing = db.session.query(ExcipientSynonym).filter(ExcipientSynonym._lower_name.in_(token_list)).first()
                        if synonym_existing is not None:
                            excipient_existing = db.session.query(Excipient).filter(Excipient.excipient_id == synonym_existing.excipient_fk).first()
                            if excipient_existing is not None:
                                if excipient_existing.excipient_id is not None:
                                    # if not brand.excipients.filter(excipient_id == excipient_existing.excipient_id).first():
                                    #     brand.excipients.append(excipient_existing)
                                    if not excipient_existing in brand.excipients:
                                        brandExcipientMap = BrandExcipientMap(
                                            brand_fk=brand.brand_id,
                                            excipient_fk=excipient_existing.excipient_id
                                        )
                                        db.session.add(brandExcipientMap)
                                        count_brand_excipient += 1
                                        logger.debug("Added Brand relation {} for Excipient {}".format(brand.name, excipient_existing.token))
                        else:
                            with open(output_file, 'a+') as output:
                                try:
                                    output.write(str(brand.brand_id) + ': ' + excipient_token.encode('utf-8'))
                                    output.write('\n')
                                except UnicodeDecodeError as e:
                                    pass
                else:
                    if description:
                        if len(description.lower().split('inactive ingredients')) >= 2:
                            parts = description.lower().split('inactive ingredients')[1].split('.')[0]
                        elif len(description.lower().split('inactive ingredient')) >= 2:
                            parts = description.lower().split('inactive ingredient')[1].split('.')[0]
                        else:
                            parts = description

                        tokens=parts.split(',')

                        for token in tokens:
                            token_list = []
                            excipient_token = string_to_lower(token)
                            token_list.append(excipient_token)
                            token_list.append(excipient_token+'s')
                            # excipient_existing = db.session.query(Excipient).filter(Excipient.token.in_(token_list)).first()
                            synonym_existing = db.session.query(ExcipientSynonym).filter(ExcipientSynonym._lower_name.in_(token_list)).first()
                            if synonym_existing is not None:
                                excipient_existing = db.session.query(Excipient).filter(Excipient.excipient_id == synonym_existing.excipient_fk).first()
                                if excipient_existing is not None:
                                    if excipient_existing.excipient_id is not None:
                                        # if not brand.excipients.filter(brand.excipients.excipient_id == excipient_existing.excipient_id).first():
                                            if not excipient_existing in brand.excipients:
                                                # brand.excipients.append(excipient_existing)
                                                brandExcipientMap = BrandExcipientMap(
                                                              brand_fk = brand.brand_id,
                                                              excipient_fk=excipient_existing.excipient_id
                                                            )
                                                db.session.add(brandExcipientMap)
                                                count_brand_excipient += 1
                                                logger.debug("Added Brand relation {} for Excipient {}".format(brand.name, excipient_existing.token))
                                                db.session.commit()
                            else:
                                with open(output_file, 'a+') as output:
                                    try:
                                        output.write(str(brand.brand_id) + ': ' + excipient_token.encode('utf-8'))
                                        output.write('\n')
                                    except UnicodeDecodeError as e:
                                        pass


                if not substance_names:
                    if generic_name:
                        substance_names = generic_name.split(',')

                if substance_names:
                    for substance_name in substance_names:
                        name = str(substance_name).strip().upper()
                        substance_token = string_to_token(name)
                        substance_existing = db.session.query(Substance).filter(Substance.token==substance_token).first()
                        if substance_existing is None:
                            substance = Substance(name=substance_name,
                                                  token=substance_token)
                            db.session.add(substance)
                            logger.debug("New Substance entry with {}".format(substance.name))
                            count_substance += 1
                            db.session.commit()
                        else:
                            substance = substance_existing
                            logger.debug("Substance {} exists. No need to create a new entry".format(substance.name))

                        if brand:
                            if not substance.brands.filter_by(brand_id=brand.brand_id).first():
                                substance.brands.append(brand)
                                db.session.add(substance)
                                count_substance_brand += 1
                                logger.debug("Added Brand relation {} for Substance {}".format(brand.name,
                                                                                               substance.name))
                                db.session.commit()

            db.session.commit()

    return count_brand, count_brand_excipient, count_substance, count_substance_brand

# def populate_brand_details_table(fda_json_data, brand_id, logger=logging):
#     fda_results = fda_json_data['results']
#     brand = db.session.query(Brand).filter(Brand.brand_id == brand_id).first()
#
#     count_brand = 0
#     count_substance = 0
#     count_substance_brand = 0
#     count_brand_excipient = 0
#     if brand.brand_id is None:
#         return count_brand, count_brand_excipient, count_substance, count_substance_brand
#
#     for index, result in enumerate(fda_results):
#         brand = generic = route = manufacturer = substances = None
#         if result['openfda']:
#             if result['openfda'].get('brand_name', None):
#                 brand = str(result['openfda'].get('brand_name', None)[0]).strip().upper()
#             if result['openfda'].get('route', None):
#                 route = str(result['openfda'].get('route', None)[0]).strip().upper()
#             if result['openfda'].get('manufacturer_name', None):
#                 manufacturer = str(result['openfda'].get('manufacturer_name', None)[0]).strip().upper()
#             if result['openfda'].get('substance_name', None):
#                 substances = result['openfda'].get('substance_name', None)
#             if result['openfda'].get('generic_name', None):
#                 generic = str(result['openfda'].get('generic_name', None)[0]).strip().upper()
#
#             excipient_brand = None
#
#             if brand:
#                 brand_existing = db.session.query(Brand).filter(Brand.name == brand).first()
#                 if brand_existing is None:
#                     excipient_brand = Brand(brand_name=brand,
#                                             brand_route=route,
#                                             manufacturer=manufacturer)
#
#                     logger.debug("New Brand entry with {}".format(excipient_brand.name))
#                     count_brand += 1
#                     db.session.add(excipient_brand)
#                 # db.session.commit()
#                 else:
#                     excipient_brand = brand_existing
#                     logger.debug("Brand {} exists. No need to create a new entry".format(excipient_brand.brand_name))
#
#                 if not excipient_brand.excipients.filter(excipient_id == excipient.excipient_id).first():
#                     excipient_brand.excipients.append(excipient)
#                     db.session.add(excipient_brand)
#                     count_brand_excipient += 1
#                     logger.debug(
#                         "Added Brand relation {} for Excipient {}".format(excipient_brand.brand_name, excipient.token))
#
#             if not substances:
#                 if generic:
#                     substances = generic.split(',')
#
#             if substances:
#                 for substance in substances:
#                     substance_name = str(substance).strip().upper()
#                     substance_existing = db.session.query(Substance).filter(
#                         Substance.substance_name == substance_name).first()
#                     if substance_existing is None:
#                         excipient_substance = Substance(substance_name=substance_name)
#                         db.session.add(excipient_substance)
#                         logger.debug("New Substance entry with {}".format(excipient_substance.substance_name))
#                         count_substance += 1
#                     else:
#                         excipient_substance = substance_existing
#                         logger.debug("Substance {} exists. No need to create a new entry".format(
#                             excipient_substance.name))
#                     if excipient_brand:
#                         if not excipient_substance.brands.filter_by(brand_id=excipient_brand.brand_id).first():
#                             excipient_substance.brands.append(excipient_brand)
#                             db.session.add(excipient_substance)
#                             count_substance_brand += 1
#                             logger.debug("Added Brand relation {} for Substance {}".format(excipient_brand.brand_name,
#                                                                                            excipient_substance.substance_name))
#
#     db.session.commit()
#     return count_brand, count_brand_excipient, count_substance, count_substance_brand


def load_data_from_fda(searchby, excipient_names, skip=0, fda_api_base=None, fda_path=DEFAULT_FDA_DRUG_PATH):
    """ this sends get request for a given excipient name to fda website
        and returns the json result"""
    fda_api_base = fda_api_base or current_app.config.get('FDA_API_BASE', 'https://api.fda.gov')
    fda_url = os.path.join(fda_api_base, fda_path)
    searchby=searchby
    try:
        fda_response = requests.get(fda_url,
                                     headers={
                                         'Accept': 'application/json',
                                     },
                                     params={
                                         'limit': 100,
                                         'skip': skip,
                                         'api_key': 'JJfcHf0nJdi2g4qtXZUNeN9pysKFI7XEoppAvzx0',
                                         'search': 'effective_time:[19600101 TO 20170117] AND '+searchby+':"' + excipient_names + '"'.replace(' ', '+')

                                         # 'search': 'effective_time:[19600101 TO 20170117] AND inactive_ingredient:"' + excipient_names + '"'.replace(' ', '+')
                                         #'search': 'effective_time:[19600101 TO 20170117] AND "' + excipient_names + '"'.replace(' ', '+')

                                     })
        fda_response.raise_for_status()
        fda_json_data = fda_response.json()


    except HTTPError as e:
        fda_json_data = None

    return fda_json_data, fda_response


def string_to_token(token):
    token = token.replace(':', ' ')
    token = token.strip().lower()
    token = token.replace(' ', '_').replace('/', '_')
    token = ''.join(c for c in token if c.isalnum() or c in ('_', '-', '.'))
    return token

def string_to_lower(token):
    token = token.replace(':', ' ')
    token = token.strip().lower()
    return token
