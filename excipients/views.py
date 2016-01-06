from collections import OrderedDict

from rdalchemy.rdalchemy import tanimoto_threshold
from flask import(
    abort,
    json,
    render_template,
    request,
    current_app,
    make_response,
)
from sqlalchemy import or_
from sqlalchemy.orm import with_polymorphic
from .core import (
    app,
    db,
    excel,
)
from .actions import find_similar_in_zinc
from .models import (
    KINDS_OF_EXCIPIENTS,
    Excipient,
    MolecularExcipient,
    NonExcipient,
    ExcipientDosage,
    func,
    coerse_to_mol,
    MoleculeMixin)
from .helpers import (
    annotate_tanimoto_similarity,
    draw_mol,
    represent_mol,
    extract_query_mol,
    get_molecules_for_view,
    get_similarity_parameters,
    get_similar_molecules,
    run_similar_molecules_query,
)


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
        constraints.append(cls.name.match(this_request.args['q']))

    if 'route' in this_request.args:
        constraints.append(cls.dosages.any(ExcipientDosage.route.match(this_request.args['route'])))

    excipients = excipients.filter(*constraints)
    excipients = excipients.order_by(sorting)

    if not this_request.args.get('download'):
        excipients = excipients.paginate(page=page, per_page=per_page)

    return excipients, extra_context


def expand_excipients(excipients):
    # smiles, name, route, form, cas, unii, potency_amount, potency_unit
    for excipient in excipients:
        name = excipient.name
        smiles  = getattr(excipient, 'smiles', '')
        zinc = ' '.join(getattr(excipient, 'zinc_ids', ()))

        cas = ' '.join(s.value for s in excipient.synonym_entries if s.kind == 'CAS')
        unii = ' '.join(s.value for s in excipient.synonym_entries if s.kind == 'UNII')

        dosages = excipient.dosages
        if dosages:
            for dosage in excipient.dosages:
                yield OrderedDict([
                    ('smiles', smiles),
                    ('name', name),
                    ('cas', cas),
                    ('unii', unii),
                    ('zinc', zinc),
                    ('route', dosage.route),
                    ('form', dosage.form),
                    ('potency_amount', dosage.potency_amount),
                    ('potency_units', dosage.potency_units)
                ])
        else:
            yield OrderedDict([
                ('smiles', smiles),
                ('name', name),
                ('cas', cas),
                ('unii', unii),
                ('zinc', zinc),
                ('route', ''),
                ('form', ''),
                ('potency_amount', ''),
                ('potency_units', '')
            ])


def show_excipients(template, excipients, **kwargs):

    if 'download' not in request.args:
        kwargs.setdefault('page_query_args', request.args.copy())
        if 'page' in kwargs['page_query_args']:
            del kwargs['page_query_args']['page']
        return render_template(template, excipients=excipients, **kwargs)
    elif request.args['download'] in ('xls', 'xlsx', 'csv', 'tsv', 'ods'):
        records = list(expand_excipients(excipients))  # This is stupid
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

######################################################################################################################


@app.route('/excipients/unresolved/')
def unresolved_excipients_list():
    excipients, extra_context = get_excipients(Excipient, request)
    return show_excipients('excipients/table.html',
                           excipients=excipients,
                           title='Unresolved Excipients',
                           include_structure=False,
                           include_reason=False,
                           **extra_context)


@app.route('/excipients/molecular/')
def molecular_excipients_list():
    excipients, extra_context = get_excipients(MolecularExcipient, request)
    return show_excipients('excipients/tile.html',
                           excipients=excipients,
                           title='Molecular Excipients',
                           include_structure=True,
                           include_reason=False,
                           **extra_context)


@app.route('/excipients/non-excipient/')
def non_excipients_list():
    excipients, extra_context = get_excipients(NonExcipient, request)
    return show_excipients('excipients/tile.html',
                           excipients=excipients,
                           title='Non-Excipients',
                           include_structure=True,
                           include_reason=True,
                           **extra_context)


@app.route('/excipients/')
def search_excipients():
    try:
        attempt, _input, _errors = extract_query_mol(request.args, use_param='q', onerror_fail=False)
    except ValueError:
        attempt = None

    if attempt is not None:
        kind = MolecularExcipient
        also_search = [NonExcipient]
    else:
        kind = Excipient
        also_search = [MolecularExcipient, NonExcipient]

    excipients, extra_context = get_excipients(kind, request, allowed_subclasses=also_search)

    return show_excipients('excipients/tile.html',
                           excipients=excipients,
                           title='Search All Molecular Excipients',
                           include_structure=True,
                           include_reason=True,
                           **extra_context)


@app.route('/excipients/deprecated/')
def deprecated_excipients_list():
    excipients, extra_context = get_excipients(Excipient, request,
                                               allowed_subclasses=[MolecularExcipient, NonExcipient],
                                               deprecated=True)
    return show_excipients('excipients/tile.html',
                           title='Old and Obsolete Excipients',
                           excipients=excipients,
                           include_structure=True,
                           include_reason=True,
                           **extra_context)



@app.route('/excipients/<token>/')
def excipient_detail(token):
    excipient = db.session.query(Excipient).filter(Excipient.token == token).first()
    if excipient is None:
        raise abort(404)
    return render_template('excipients/detail.html',
                           excipient=excipient)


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



