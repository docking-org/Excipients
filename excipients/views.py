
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
)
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

    excipients = cls.query.filter(cls.only_of_kind).order_by(cls.name)

    if 'q' in this_request.args:
        excipients = excipients.filter(cls.name.match(this_request.args['q']))

    excipients = excipients.paginate(page=page, per_page=per_page)

    return excipients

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
    return render_template('excipients/table.html',
                           title='Unresolved Excipients',
                           excipients=get_excipients(Excipient, request),
                           include_image=False,
                           include_reason=False)


@app.route('/excipients/molecular/')
def molecular_excipients_list():
    return render_template('excipients/tile.html',
                           title='Molecular Excipients',
                           excipients=get_excipients(MolecularExcipient, request),
                           include_image=True,
                           include_reason=False)


@app.route('/excipients/non-excipient/')
def non_excipients_list():
    return render_template('excipients/tile.html',
                           title='Non-Excipients',
                           excipients=get_excipients(NonExcipient, request),
                           include_image=True,
                           include_reason=True)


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
                                 count=current_app.config.get('ZINC_SIMILARITY_LIMIT', 4))

    return make_response(json.dumps(found), 200, {'mime_type': 'application/json'})
