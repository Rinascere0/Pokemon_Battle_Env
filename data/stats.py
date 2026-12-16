"""Nature table and the stat formula (was engine/ids.py Nature + engine/queries.py gen_stats, stage 6b)."""


Nature = {'Adamant': ('Atk', 'SpA'),
          'Bold': ('Def', 'Atk'),
          'Brave': ('Atk', 'Spe'),
          'Calm': ('SpD', 'SpA'),
          'Careful': ('SpD', 'SpA'),
          'Gentle': ('SpD', 'Def'),
          'Hasty': ('Spe', 'Def'),
          'Impish': ('Def', 'SpA'),
          'Jolly': ('Spe', 'SpA'),
          'Lax': ('Def', 'SpD'),
          'Lonely': ('Atk', 'Def'),
          'Mild': ('SpA', 'Def'),
          'Modest': ('SpA', 'Atk'),
          'Naive': ('Spe', 'SpD'),
          'Naughty': ('Atk', 'SpD'),
          'Quiet': ('SpA', 'Spe'),
          'Rash': ('SpA', 'SpD'),
          'Relaxed': ('Def', 'Spe'),
          'Sassy': ('SpD', 'Spe'),
          'Timid': ('Spe', 'Atk')}


def gen_stats(sp, evs, ivs, lv, nature):
    stats = {}
    stats['hp'] = int((sp['hp'] * 2 + ivs['hp'] + evs['hp'] / 4) * lv / 100 + 10 + lv)
    for ID in ['atk', 'def', 'spa', 'spd', 'spe']:
        stats[ID] = int((sp[ID] * 2 + ivs[ID] + evs[ID] / 4) * lv / 100 + 5)
    if nature in Nature:
        buf, deb = Nature[nature]
        buf = buf.lower()
        deb = deb.lower()
        stats[buf] = int(stats[buf] * 1.1)
        stats[deb] = int(stats[deb] * 0.9)
    return stats
