from collections import OrderedDict
from collections import defaultdict
import re
import requests
from .rdalchemy import tanimoto_threshold
from flask import(
    abort,
    json,
    render_template,
    send_from_directory,
    request,
    current_app,
    make_response,
    redirect,
    jsonify

)
from sqlalchemy import (
    func,
    or_,
)
from .core import (
    app,
    db,
    excel,
)

from .models import (
    Excipient,
    MolecularExcipient,
    NonExcipient,
    ExcipientDosage,
    MoleculeMixin,
    Brand,
    Substance,
    ExcipientFunction,
    RegulatoryStatus,
    ExcipientSynonym

)

from .actions import (
    find_similar_in_zinc,
    write_excipients_to_records,
    write_substances_to_records,
    write_brands_to_records,
    write_excipient_to_substance_to_records
)

from .helpers import (
    draw_mol,
    extract_query_mol
)

ROUTE_KINDS=['ORAL',
             'TOPICAL',
             'INTRAVENOUS',
             'OPHTHALMIC',
             'IV(INFUSION)',
             'INTRAMUSCULAR',
             'VAGINAL',
             'SUBCUTANEOUS',
             'TRANSDERMAL',
             'IM - IV',
             'RECTAL',
             'NASAL',
             'SUBLINGUAL',
             'BUCCAL',
             'AURICULAR',
             'INHALATION',
             ]

def get_excipients(cls, this_request,
                   constraints=None,
                   per_page=None,
                   allowed_subclasses=None,
                   deprecated=False):
    page = int(this_request.args.get('page', 1))
    per_page = per_page or current_app.config.get('ITEMS_PER_PAGE', 36)
    constraints = constraints or []
    allowed_kinds = [cls.only_of_kind]
    excipients = cls.query
    if allowed_subclasses is not None:
        excipients = excipients.with_polymorphic(allowed_subclasses)
        allowed_kinds += [sub.only_of_kind for sub in allowed_subclasses]

    if excipients is not None:
        constraints.append(Excipient.deprecated == deprecated)

    constraints.append(or_(*allowed_kinds))
    extra_context = {}

    if issubclass(cls, MoleculeMixin):
        mol, _input, _errors = extract_query_mol(request.args, use_param='q', onerror_fail=False)
        if mol is None:
            approach = 'name'
        else:
            approach = this_request.args.get('approach', 'either').lower()
    else:
        mol = None
        approach = 'name'

    sorting = cls.name
    a = None
    if mol is not None and approach != 'name':
        if mol is not None:
            structure = cls.get_element(mol)
            extra_context['query_structure'] = structure

            structure_constraints = []
            if approach in ('similar', 'any', 'either'):
                extra_context['query_fingerprint'] = cls.get_fingerprint(structure)
                fingerprint = cls.get_fingerprint(structure.bind)
                structure_constraints.append(cls.fp.tanimoto_similar(fingerprint))
                sorting = cls.fp.tanimoto_nearest_neighbors(fingerprint)
            if approach in ('contains', 'any', 'either'):
                structure_constraints.append(cls.structure.match(structure))

            if structure_constraints:
                constraints.append(or_(*structure_constraints))

    elif 'q' in this_request.args and approach in ('name', 'any'):
        q = str(this_request.args['q'])
        a = q
	# if re.match(r"(\d+)\-(\d+)\-(\d+)", q) or re.match(r"(\w+)(\d+)", q) or ('&' in q) or ('|' in q) :
            # constraints.append(cls.synonyms.any(ExcipientSynonym.value.match(q)))
        # else:
        haystack = func.to_tsvector('english', ExcipientSynonym.value)
        needle = func.plainto_tsquery('english', q)
        constraints.append(cls.synonyms.any(haystack.op('@@')(needle)))
        #if '&' in q or '|' in q:
        #constraints.append(cls.name.match(q))
        #else:
        # haystack = func.to_tsvector('english', cls.name)
        # needle = func.plainto_tsquery('english', q)
        # constraints.append(haystack.op('@@')(needle))
    if 'route' in this_request.args:
        route = this_request.args['route']
        if route=='others':
            constraints.append(cls.dosages.any(~ExcipientDosage.route.in_(ROUTE_KINDS)))
        else:
            constraints.append(cls.dosages.any(ExcipientDosage.route.ilike(this_request.args['route'])))

    if 'function' in this_request.args:
        constraints.append(cls.functions.any(ExcipientFunction.function_type.ilike(this_request.args['function'])))

    if 'status' in this_request.args:
        constraints.append(cls.status.any(RegulatoryStatus.status_type.ilike(this_request.args['status'])))
    if mol is None and a is not None:
        excipients = excipients.filter(Excipient.name.like('%{0}%'.format(a.upper())))
    else:
        excipients = excipients.filter(*constraints)
    excipients = excipients.order_by(sorting)

    functions = db.session.query(ExcipientFunction).filter(ExcipientFunction.excipients != None).all()
    statuses = db.session.query(RegulatoryStatus).filter(RegulatoryStatus.excipients != None).all()


    if not this_request.args.get('download'):
        excipients = excipients.paginate(page=page, per_page=per_page)

    return excipients, extra_context, functions, statuses


def show_excipients(template, excipients, functions, statuses, **kwargs):

    if 'download' not in request.args:
        kwargs.setdefault('page_query_args', request.args.copy())
        if 'page' in kwargs['page_query_args']:
            del kwargs['page_query_args']['page']
        return render_template(template, excipients=excipients, functions=functions, statuses=statuses, **kwargs)
    elif request.args['download'] in ('xls', 'xlsx', 'csv', 'tsv', 'ods'):
        records = list(write_excipients_to_records(excipients, name=False))  # This is stupid
        response = excel.make_response_from_records(records, request.args['download'])
        response.headers['Content-Disposition']  = 'attachment; filename=excipients.{}'.format(request.args['download'])
        return response
    else:
        pass


@app.route('/')
@app.route('/index')
def index():
    return render_template('home.html', request=request)


@app.route('/draw')
def draw():
    variant = request.args.get('variant', 'normal')
    structure, _input, _error = extract_query_mol(request.args)
    if _error is not None:
        abort(400)
    else:
        return draw_mol(structure, format='png', variant=variant)


@app.route('/excipients/unresolved/')
def unresolved_excipients_list():
    excipients, extra_context, functions, statuses = get_excipients(Excipient, request)
    return show_excipients('excipients/table.html',
                           excipients=excipients,
                           title='Unresolved Excipients',
                           include_structure=False,
                           include_reason=False,
                           functions=functions,
                           statuses=statuses,
                           **extra_context)


@app.route('/excipients/molecular/')
def molecular_excipients_list():
    excipients, extra_context, functions, statuses = get_excipients(MolecularExcipient, request)
    return show_excipients('excipients/tile.html',
                           excipients=excipients,
                           title='Molecular Excipients',
                           include_structure=True,
                           include_reason=False,
                           functions=functions,
                           statuses=statuses,
                           **extra_context)


@app.route('/excipients/non-excipient/')
def non_excipients_list():
    excipients, extra_context, functions, statuses = get_excipients(NonExcipient, request)
    return show_excipients('excipients/tile.html',
                           excipients=excipients,
                           title='Non-Excipients',
                           include_structure=True,
                           include_reason=True,
                           functions=functions,
                           statuses=statuses,
                           **extra_context)


@app.route('/excipients/')
def search_excipients():
    try:
        attempt, _input, _errors = extract_query_mol(request.args, use_param='q', onerror_fail=False)
    except ValueError:
        attempt = None
    # checking if mol object is returned
    # if yes get the MolecularExcipient
    if attempt is not None:
        kind = MolecularExcipient
        also_search = [NonExcipient]
    # if not then Excipient
    else:
        kind = Excipient
        also_search = [MolecularExcipient, NonExcipient]

    excipients, extra_context, functions, statuses = get_excipients(kind, request, allowed_subclasses=also_search)


    return show_excipients('excipients/tile.html',
                           excipients=excipients,
                           title='Search All Molecular Excipients',
                           include_structure=True,
                           include_reason=True,
                           functions=functions,
                           statuses=statuses,
                           **extra_context)


@app.route('/excipients/rarely-used/')
def unused_excipients_list():
    excipients, extra_context, functions, statuses = get_excipients(Excipient, request,
                                               allowed_subclasses=[MolecularExcipient, NonExcipient],
                                               deprecated=True)
    return show_excipients('excipients/tile.html',
                           title='Rarely Used Excipients',
                           excipients=excipients,
                           include_structure=True,
                           include_reason=True,
                           functions=functions,
                           statuses=statuses,
                           **extra_context)


@app.route('/excipients/<token>/')
def excipient_detail(token):
    excipient = db.session.query(Excipient).filter(Excipient.token == token).first()

    if excipient is None:
        raise abort(404)

    substances = db.session.query(Brand.brand_id, Brand.name.label('brand_name'), Brand.token.label('brand_token'), Brand.status.label('brand_status'),
                                  Substance.substance_id, Substance.name.label('substance_name'), Substance.token.label('substance_token'),
                                  Substance.zincids, Substance.structure,
                                  Excipient.excipient_id). \
        join(Brand, Substance.brands).join(Excipient, Brand.excipients).filter(
        Excipient.excipient_id == excipient.excipient_id).order_by(Brand.brand_id, Substance.substance_id).all()

    substance_dict = dict()
    brand_dict = defaultdict(list)

    if substances is not None:
        substance_list = []
        brand_names = {}
        brand_id = None
        for substance in substances:
            if brand_id != substance.brand_id:
                if substance_list:
                    substance_name = ','.join(substance_list)
                    if substance_name not in substance_dict:
                        substance_dict[substance_name] = substance_list
                    brand_dict[substance_name].append(brand_names)
                    substance_list = []
                    brand_names = {}

            substance_list.append(str(substance.substance_name))
            brand_id = substance.brand_id
            brand_names['brand_id'] = str(substance.brand_id)
            brand_names['brand_name'] = str(substance.brand_name)
            brand_names['brand_token'] = str(substance.brand_token)
            brand_names['brand_status'] = str(substance.brand_status)

    if 'download' not in request.args:

        return render_template('excipients/detail.html',
                               excipient=excipient,
                               brand_dict=brand_dict,
                               substance_dict=substance_dict)

    elif request.args['download'] in ('xls', 'xlsx', 'csv', 'tsv', 'ods'):

        all_substances = db.session.query(Substance). \
            join(Brand, Substance.brands).join(Excipient, Brand.excipients).filter(
            Excipient.excipient_id == excipient.excipient_id).distinct(Substance.name).all()

        records = list(write_excipient_to_substance_to_records(excipient, all_substances))  # This is stupid
        response = excel.make_response_from_records(records, request.args['download'])
        response.headers['Content-Disposition'] = 'attachment; filename=substances.{}'.format(request.args['download'])
        return response
    else:
        pass

@app.route('/apis/')
def substances_list():
    constraints=[]
    extra_context = {}

    substances=Substance.query
    sorting = Substance.name

    if 'q' in request.args:
        q = str(request.args['q'])
        haystack = func.to_tsvector('english', Substance.name)
        needle = func.plainto_tsquery('english', q)
        constraints.append(haystack.op('@@')(needle))

    substances = substances.filter(*constraints)
    substances = substances.order_by(sorting)

    page = int(request.args.get('page', 1))
    per_page = current_app.config.get('ITEMS_PER_PAGE', 36)

    if 'sort_on' in request.args:
        sort_on = str(request.args['sort_on'])
        if sort_on=='name':
            sorting = Substance.name
            substances = substances.order_by(sorting)

    if 'download' not in request.args:
        substances = substances.paginate(page=page, per_page=per_page)
        extra_context.setdefault('page_query_args', request.args.copy())
        if 'page' in extra_context['page_query_args']:
            del extra_context['page_query_args']['page']
        return render_template('excipients/substances_list.html',
                               substances=substances,
                               title='Active Ingredients',
                               **extra_context)

    elif request.args['download'] in ('xls', 'xlsx', 'csv', 'tsv', 'ods'):

        records = list(write_substances_to_records(substances))  # This is stupid
        response = excel.make_response_from_records(records, request.args['download'])
        response.headers['Content-Disposition'] = 'attachment; filename=substances.{}'.format(request.args['download'])
        return response
    else:
        pass

@app.route('/api/<token>/')
def substance_detail(token):
    # url decode token
    token = requests.utils.unquote(token.strip().lower())
    if " " in token:
        token = token.replace(" ", "_")
    substance_token=str(token).lower()
    constraints = []
    substance=Substance.query.filter(Substance.token==substance_token).first()
    if substance is None:
        return render_template('404.html')
    constraints.append(Excipient.substances.any(Substance.substance_id.in_((substance.substance_id,))))
    excipients=Excipient.query.filter(*constraints)

    excipients_count= excipients.count()
    brands_count= substance.brands.count()

    return render_template('excipients/substance_detail.html',
                           excipients=excipients,
                           substance=substance,
                           excipients_count=excipients_count,
                           brands_count=brands_count
                           )

@app.route('/products/')
def brands_list():
    constraints=[]
    extra_context = {}

    brands=Brand.query
    # sorting = Brand.name

    if 'q' in request.args:
        q = str(request.args['q'])
        haystack = func.to_tsvector('english', Brand.name)
        needle = func.plainto_tsquery('english', q)
        constraints.append(haystack.op('@@')(needle))

    brands = brands.filter(*constraints)
    # brands = brands.order_by(brands.brand_name)
    page = int(request.args.get('page', 1))
    per_page = current_app.config.get('ITEMS_PER_PAGE', 36)

    if 'sort_on' in request.args:
        sort_on = str(request.args['sort_on'])
        if sort_on=='name':
            sorting = Brand.name
        elif sort_on=='manufacturer':
            sorting=Brand.manufacturer
        else:
            sorting=Brand.route
        brands = brands.order_by(sorting)

    if 'download' not in request.args:
        brands = brands.paginate(page=page, per_page=per_page)
        extra_context.setdefault('page_query_args', request.args.copy())
        if 'page' in extra_context['page_query_args']:
            del extra_context['page_query_args']['page']
        return render_template('excipients/brands_list.html',
                               brands=brands,
                               title='Products',
                               **extra_context)

    elif request.args['download'] in ('xls', 'xlsx', 'csv', 'tsv', 'ods'):
        records = list(write_brands_to_records(brands))  # This is stupid
        response = excel.make_response_from_records(records, request.args['download'])
        response.headers['Content-Disposition'] = 'attachment; filename=substances.{}'.format(request.args['download'])
        return response

    else:
        pass


@app.route('/product/<id>/')
def brand_detail(id):

    if not id.isdigit():
        brand_name = str(id).lower().replace("_", " ")
        brand = Brand.query.filter(func.lower(Brand.name) == brand_name).first()
    else:
        brand_id = int(id)
        brand=Brand.query.filter(Brand.brand_id == brand_id).first()
    if brand is None:
        return render_template('404.html')
    excipient_count=brand.excipients.count()
    substance_count=brand.substances.count()
    return render_template('excipients/brand_detail.html',
                           brand=brand,
                           excipient_count=excipient_count,
                           substance_count=substance_count
                           )


# TODO: The meat of these should be moved to actions


@app.route('/proxy/zinc-analogs.json')
def get_zinc_analogs():
    name = request.args.get('for', None)
    if not name:
        raise abort(400)

    query = db.session.query(MolecularExcipient)
    query = query.filter(or_(MolecularExcipient.name == name,
                             MolecularExcipient.token == name))
    excipient = query.first()

    if not excipient:
        raise abort(404)

    smiles = excipient.smiles

    found = find_similar_in_zinc(smiles,
                                 subset=current_app.config.get('ZINC_SIMILARITY_SUBSET', 'for-sale'),
                                 threshold=current_app.config.get('ZINC_SIMILARITY_THRESHOLD', 70),
                                 count=current_app.config.get('ZINC_SIMILARITY_LIMIT', 4),
                                 zinc_api_base=current_app.config.get('ZINC_SIMILARITY_API_BASE',
                                                                      'http://zinc15.docking.org'))

    return make_response(json.dumps(found), 200, {'mime_type': 'application/json'})


@app.route('/proxy/convert.mol')
def convert_to_molfile():
    mol, _input, _errors = extract_query_mol(request.args,
                                             use_param='from',
                                             embed=request.args.get('coords'))
    structure = MolecularExcipient.get_element(mol)

    if request.args.get('to', '').lower() == 'sdf':
        molfile = structure.as_sdf
        return make_response(molfile, 200, {'mime_type': 'chemical/x-mdl-molfile'})
    else:
        return make_response('', 204)


@app.route('/proxy/excipients/autocomplete.json')
def excipients_autocomplete_key():
    q = request.args.get('q', '')
    list = []
    json_synonyms = {}
    constraints = []
    haystack = func.to_tsvector('english', ExcipientSynonym.value)
    needle = func.plainto_tsquery('english', q)
    # constraints.append(ExcipientSynonym.synonyms.any(haystack.op('@@')(needle)))
    synonyms = db.session.query(ExcipientSynonym.value).filter(haystack.op('@@')(needle)).all()
    # synonyms = db.session.query(ExcipientSynonym.value).filter(ExcipientSynonym.value.startswith(q.upper())).all()

    for synonym in synonyms:
        list.append(synonym.value)
    json_synonyms['synonyms']=list
    return make_response(json.dumps(json_synonyms), 200, {'mime_type': 'application/json'})

@app.route('/proxy/products/autocomplete.json')
def products_autocomplete_key():
    q = request.args.get('q', '')
    list = []
    json_names = {}
    names = db.session.query(Brand.name).filter(Brand.name.startswith(q.lower())).all()
    for name in names:
        list.append(name.name)
    json_names['names']=list
    return make_response(json.dumps(json_names), 200, {'mime_type': 'application/json'})

@app.route('/proxy/substances/autocomplete.json')
def substances_autocomplete_key():
    q = request.args.get('q', '')
    list = []
    json_names = {}
    names = db.session.query(Substance.name).filter(Substance.name.startswith(q.upper())).all()
    for name in names:
        list.append(name.name)
    json_names['names']=list
    return make_response(json.dumps(json_names), 200, {'mime_type': 'application/json'})

@app.route('/robots.txt')
def static_from_root():
    return send_from_directory(app.static_folder, request.path[1:])

