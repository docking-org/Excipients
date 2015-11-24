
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
)
from .actions import find_similar_in_zinc
from .models import (
    KINDS_OF_EXCIPIENTS,
    Excipient,
    MolecularExcipient,
    NonExcipient,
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


def get_excipients(cls, this_request, per_page=None, allowed_subclasses=None):
    page = int(this_request.args.get('page', 1))
    per_page = per_page or current_app.config.get('ITEMS_PER_PAGE', 36)

    allowed_kinds = [cls.only_of_kind]
    excipients = cls.query
    if allowed_subclasses is not None:
        excipients = excipients.with_polymorphic(allowed_subclasses)
        allowed_kinds += [sub.only_of_kind for sub in allowed_subclasses]

    excipients = excipients.filter(or_(*allowed_kinds))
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
                excipients = excipients.filter(or_(*structure_constraints))

    elif 'q' in this_request.args and approach in ('name', 'any'):
        excipients = excipients.filter(cls.name.match(this_request.args['q']))

    excipients = excipients.order_by(sorting)
    excipients = excipients.paginate(page=page, per_page=per_page)

    return excipients, extra_context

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
    page_query_args = request.args.copy()
    if 'page' in page_query_args:
        del page_query_args['page']
    return render_template('excipients/table.html',
                           title='Unresolved Excipients',
                           excipients=excipients,
                           include_image=False,
                           include_reason=False,
                           page_query_args=page_query_args,
                           **extra_context)


@app.route('/excipients/molecular/')
def molecular_excipients_list():
    excipients, extra_context = get_excipients(MolecularExcipient, request)
    page_query_args = request.args.copy()
    if 'page' in page_query_args:
        del page_query_args['page']
    return render_template('excipients/tile.html',
                           title='Molecular Excipients',
                           excipients=excipients,
                           include_image=True,
                           include_reason=False,
                           page_query_args=page_query_args,
                           **extra_context)


@app.route('/excipients/non-excipient/')
def non_excipients_list():
    excipients, extra_context = get_excipients(NonExcipient, request)
    page_query_args = request.args.copy()
    if 'page' in page_query_args:
        del page_query_args['page']
    return render_template('excipients/tile.html',
                           title='Non-Excipients',
                           excipients=excipients,
                           include_image=True,
                           include_reason=True,
                           page_query_args=page_query_args,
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
    page_query_args = request.args.copy()
    if 'page' in page_query_args:
        del page_query_args['page']

    return render_template('excipients/tile.html',
                           title='Search All Molecular Excipients',
                           excipients=excipients,
                           include_image=True,
                           include_reason=True,
                           page_query_args=page_query_args,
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



