"""Pure query-side rules for held items (stage 5, batch 5e-2)."""

from engine.hooks import item
from engine.rules.items import ATTR_BERRIES


@item('may_switch_or_act', 'choiceband')
@item('may_switch_or_act', 'choicespecs')
@item('may_switch_or_act', 'choicescarf')
def choice_lock_move(pkm, move):
    """A Choice item keeps its holder to the move it chose; before it has chosen one, nothing is kept."""
    return pkm.choice_move is not None and move != pkm.choice_move


@item('may_switch_or_act', 'assaultvest')
def assault_vest_keeps_status_moves(pkm, move):
    """An Assault Vest keeps its holder from status moves (rule fix R9, pending issue 211; as in Showdown,
    ``assaultvest``'s ``onDisableMove``): a move of the Status category may not be chosen, Me First excepted.
    The question is asked only while the item is in force, so under Magic Room, Embargo or Klutz nothing is kept."""
    return move != 'Me First' and pkm.move_infos[pkm.moves.index(move)]['category'] == 'Status'


@item('bypass_trap', 'shedshell')
def shed_shell():
    return True


@item('grounded', 'airballoon')
def air_balloon_grounded(pkm):
    return True


def _boost_stat(index):
    def boost_stat(pkm, values):
        values[index] *= 1.5
    return boost_stat


for _id, _index in (('choiceband', 0), ('choicespecs', 2), ('assaultvest', 3), ('choicescarf', 4)):
    item('stats', _id)(_boost_stat(_index))


@item('stats', 'eviolite')
def eviolite(pkm, values):
    if pkm.can_evo:
        values[1] *= 1.5
        values[3] *= 1.5


@item('stats', 'thickclub')
def thick_club(pkm, values):
    if pkm.name.lower().replace('-', '').replace(' ', '') in ('cubone', 'marowak', 'marowakalola', 'marowakalolatotem'):
        values[0] *= 2


@item('critical_stage', 'scopelens')
@item('critical_stage', 'razorclaw')
def critical_item():
    return 1


@item('offensive_damage_item', 'muscleband')
def muscle_band(buff, user, move_type, category, effectiveness):
    return (buff * 1.1, False) if category == 'Physical' else None


@item('offensive_damage_item', 'wiseglasses')
def wise_glasses(buff, user, move_type, category, effectiveness):
    return (buff * 1.1, False) if category == 'Special' else None


@item('offensive_damage_item', 'expertbelt')
def expert_belt(buff, user, move_type, category, effectiveness):
    return (buff * 1.2, False) if effectiveness > 1 else None


@item('offensive_damage_item', 'lifeorb')
def life_orb_damage(buff, user, move_type, category, effectiveness):
    return buff * 1.3, False


@item('offensive_damage_item', 'normalgem')
def normal_gem(buff, user, move_type, category, effectiveness):
    return (buff * 1.3, True) if move_type == 'Normal' else None


@item('offensive_damage_item', 'metronome')
def metronome(buff, user, move_type, category, effectiveness):
    return buff * (1 + 0.1 * user.metronome), False


@item('offensive_damage_item', 'souldew')
def soul_dew(buff, user, move_type, category, effectiveness):
    if user.name.lower().replace('-', '').replace(' ', '') in ('latias', 'latios') and move_type in ('Psychic', 'Dragon'):
        return buff * 1.2, False
    return None


def _type_boost(element):
    def boost_type(buff, user, move_type, category, effectiveness):
        return (buff * 1.2, False) if move_type == element else None
    return boost_type


for _id, _element in (
        ('flameplate', 'Fire'), ('charcoal', 'Fire'),
        ('meadowplate', 'Grass'), ('miracleseed', 'Grass'), ('roseincense', 'Grass'),
        ('splashplate', 'Water'), ('mysticwater', 'Water'), ('seaincense', 'Water'), ('waveincense', 'Water'),
        ('earthplate', 'Ground'), ('softsand', 'Ground'),
        ('insectplate', 'Bug'), ('silverpowder', 'Bug'),
        ('icicleplate', 'Ice'), ('nevermeltice', 'Ice'),
        ('ironplate', 'Steel'), ('metalcoat', 'Steel'),
        ('fistplate', 'Fighting'), ('blackbelt', 'Fighting'),
        ('mindplate', 'Psychic'), ('twistedspoon', 'Psychic'), ('oddincense', 'Psychic'),
        ('skyplate', 'Flying'), ('sharpbeak', 'Flying'),
        ('dreadplate', 'Dark'), ('blackglasses', 'Dark'),
        ('spookyplate', 'Ghost'), ('spelltag', 'Ghost'),
        ('stoneplate', 'Rock'), ('hardstone', 'Rock'), ('rockincense', 'Rock'),
        ('zapplate', 'Electric'), ('magnet', 'Electric'),
        ('toxicplate', 'Poison'), ('poisonbarb', 'Poison'),
        ('pixieplate', 'Fairy'),
        ('dracoplate', 'Dragon'), ('dragonfang', 'Dragon'),
        ('silkscarf', 'Normal')):
    item('offensive_damage_item', _id)(_type_boost(_element))


def _resist_super_effective(element):
    def resist_berry(buff, move_type, effectiveness):
        return (buff * 0.5, True) if move_type == element and effectiveness > 1 else None
    return resist_berry


for _berry_name, _element in ATTR_BERRIES.items():
    if _berry_name == 'Chilan Berry':
        continue
    _berry_id = _berry_name.lower().replace(' ', '')
    item('defensive_damage_item', _berry_id)(_resist_super_effective(_element))


@item('defensive_damage_item', 'chilanberry')
def chilan_berry(buff, move_type, effectiveness):
    return (buff * 0.5, True) if move_type == 'Normal' else None


@item('accuracy', 'widelens')
def wide_lens(buff, last):
    return buff * 1.1


@item('accuracy', 'zoomlens')
def zoom_lens(buff, last):
    return buff * 1.2 if last else buff


@item('accuracy_target', 'brightpowder')
def bright_powder(buff):
    return buff * 0.9
