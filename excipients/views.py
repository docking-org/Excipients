
from rdalchemy.rdalchemy import tanimoto_threshold
from flask import(
    abort,
    json,
    render_template,
    request,
    current_app, make_response)
from sqlalchemy import or_
from .core import (
    app,
    db,
)
from excipients.actions import find_similar_in_zinc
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


def get_excipients(cls, this_request):
    page = int(this_request.args.get('page', 1))
    per_page = current_app.config.get('ITEMS_PER_PAGE', 36)

    excipients = cls.query.order_by(cls.name)
    excipients = excipients.filter(cls.only_of_kind)

    extra_context = {}

    if 'q' in this_request.args:
        excipients = excipients.filter(cls.name.match(this_request.args['q']))

    if issubclass(cls, MoleculeMixin) and 'structure' in this_request.args:
        mol, _input, _errors = extract_query_mol(request.args)
        structure = cls.get_element(mol)
        extra_context['query_structure'] = structure
        if this_request.args['structure'] == 'similar':
            extra_context['query_fingerprint'] = cls.get_fingerprint(structure)
            fingerprint = cls.get_fingerprint(structure.bind)
            excipients = excipients.filter(cls.fp.tanimoto_similar(fingerprint))
        elif this_request.args['structure'] == 'contains':
            excipients = excipients.filter(cls.structure.match(structure))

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


@app.route('/excipients/')
def excipients_home():
    counts = dict([
        (kind, db.session.query(Excipient).filter(Excipient.kind == kind).count())
        for kind in KINDS_OF_EXCIPIENTS.keys()
    ])
    return render_template('excipients/home.html',
                           counts=counts)


@app.route('/excipients/unresolved/')
def unresolved_excipients_list():
    excipients, extra_context = get_excipients(Excipient, request)
    return render_template('excipients/table.html',
                           title='Unresolved Excipients',
                           excipients=excipients,
                           include_image=False,
                           include_reason=False,
                           **extra_context)


@app.route('/excipients/molecular/')
def molecular_excipients_list():
    excipients, extra_context = get_excipients(MolecularExcipient, request)
    return render_template('excipients/tile.html',
                           title='Molecular Excipients',
                           excipients=excipients,
                           include_image=True,
                           include_reason=False,
                           **extra_context)


@app.route('/excipients/non-excipient/')
def non_excipients_list():
    excipients, extra_context = get_excipients(NonExcipient, request)
    return render_template('excipients/tile.html',
                           title='Non-Excipients',
                           excipients=excipients,
                           include_image=True,
                           include_reason=True,
                           **extra_context)


@app.route('/excipients/<token>/')
def excipient_detail(token):
    excipient = db.session.query(Excipient).filter(Excipient.token == token).first()
    if excipient is None:
        raise abort(404)
    return render_template('excipients/detail.html',
                           excipient=excipient)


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
