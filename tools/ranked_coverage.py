"""Read-only coverage statistics for purchased characters and ranked replay quotas."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .ranked_fetch import DB_NAME
from .ranked_inventory import consensus, read_local
from .ranked_store import (RankedStore, SCHEMA, SFSTATS_CHARACTERS, normalized_name,
                           participant_orders)


TABLES = {
    'sources': ('sha256', 'path', 'url', 'received_utc'),
    'replays': ('replay_id',),
    'metadata': ('replay_id', 'source_sha256', 'row_json'),
    'reports': ('replay_id', 'source_sha256', 'row_json'),
    'rankings': ('source_sha256', 'fighter_id', 'character', 'rank', 'observed_at', 'basis'),
}


class CoverageSnapshot(RankedStore):
    """Snapshot only the metadata used by progress, then release the disk reader.

    All subsequent source hashes are shared in this invocation. Derived track
    blobs and controls databases are unnecessary for the coverage queries.
    """

    def __init__(self, database):
        database = Path(database).resolve()
        if not database.is_file():
            raise ValueError(f'Missing ranked database: {database}')
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.validity = {}
        try:
            self.db.executescript(SCHEMA)
            with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=30)) as source:
                source.execute('BEGIN')
                with self.db:
                    for table, columns in TABLES.items():
                        names = ','.join(columns)
                        placeholders = ','.join('?' for _ in columns)
                        self.db.executemany(f'INSERT INTO {table} ({names}) VALUES ({placeholders})',
                                            source.execute(f'SELECT {names} FROM {table}'))
        except BaseException:
            self.close()
            raise

    def _source_valid(self, sha):
        if sha not in self.validity:
            self.validity[sha] = super()._source_valid(sha)
        return self.validity[sha]


def purchased_names(root):
    roster = json.loads(read_local(Path(root) / 'derived' / 'roster.json'))['characters']
    names = {normalized_name(row['name']) for key, row in roster.items() if key != 'common'}
    if not names or not names <= set(SFSTATS_CHARACTERS.values()):
        raise ValueError('Missing or unrecognized purchased roster.')
    return names


def rank_keys(store):
    return {(row['fighter_id'], row['character']) for row in store.db.execute('''
            SELECT rankings.*,sources.url FROM rankings JOIN sources ON sources.sha256=rankings.source_sha256
            WHERE rank<=50''') if row['url'] and not row['basis'].endswith('-marked-outdated')
            and store._source_valid(row['source_sha256'])}


def counts(store, names):
    official = store.progress(sorted(names))
    ranks = rank_keys(store)
    metadata = defaultdict(list)
    for row in store.db.execute('SELECT * FROM metadata'):
        if store._source_valid(row['source_sha256']):
            metadata[row['replay_id']].append(json.loads(row['row_json']))

    metrics = {name: Counter() for name in names}
    players = {name: Counter() for name in names}
    unique = Counter()
    for row in store.db.execute('SELECT * FROM reports'):
        if not store._source_valid(row['source_sha256']):
            continue
        report = json.loads(row['row_json'])
        character_ids = report['character_ids']
        appeared = {SFSTATS_CHARACTERS[c] for c in character_ids if c in SFSTATS_CHARACTERS} & names
        unique['valid_reports_all_characters'] += 1
        if not appeared:
            continue
        unique['valid_reports_with_purchased_character'] += 1
        conflicting = bool(report.get('conflicting_source_hashes'))
        complete = bool(report['source_complete'])
        for character in appeared:
            values = metrics[character]
            values['valid_report_appearances'] += 1
            values['complete_report_appearances' if complete else 'partial_report_appearances'] += 1
            values['conflicting_report_appearances'] += int(conflicting)

        rows = metadata[row['replay_id']]
        if consensus(item['battle_type_id'] for item in rows) != 1:
            continue
        unique['ranked_mode_verified_reports'] += 1
        for character in appeared:
            metrics[character]['ranked_mode_verified_appearances'] += 1

        orders = participant_orders(rows)
        if conflicting or not any([item[1] for item in order] == character_ids for order in orders):
            continue
        unique['ranked_identity_verified_reports'] += 1
        for character in appeared:
            metrics[character]['ranked_identity_verified_appearances'] += 1

        eligible = defaultdict(set)
        for uid, cid in orders[0]:
            character = SFSTATS_CHARACTERS.get(cid)
            if character in appeared and (uid, character) in ranks:
                eligible[character].add(uid)
        if eligible:
            unique['top50_ranked_reports'] += 1
        for character, fighters in eligible.items():
            metrics[character]['top50_ranked_report_appearances'] += 1
            players[character].update(fighters)

    values = {}
    fields = ('valid_report_appearances', 'complete_report_appearances', 'partial_report_appearances',
              'conflicting_report_appearances', 'ranked_mode_verified_appearances',
              'ranked_identity_verified_appearances', 'top50_ranked_report_appearances')
    for character in sorted(names):
        stats = official['characters'][character]
        verified = stats['verified_source_matches']
        if not (stats['qualified_source_matches'] <= verified <= metrics[character]['top50_ranked_report_appearances']):
            raise ValueError(f'Coverage contradicts official ranking verification for {character}.')
        quota_ids = set(stats['quota_fighter_ids'])
        assigned = stats['assigned_player_matches']
        verified_players = stats['verified_player_matches']
        all_players = quota_ids | players[character].keys() | assigned.keys() | verified_players.keys()
        quota_per_player = official['quota_matches_per_player']
        by_player = {}
        for uid in sorted(all_players):
            assigned_count = assigned.get(uid, 0)
            by_player[uid] = {
                'top50_ranked_report_appearances': players[character][uid],
                'verified_source_matches': verified_players.get(uid, 0),
                'quota_selected': uid in quota_ids,
                'assigned_quota_matches': assigned_count,
                'quota_remaining': max(0, quota_per_player - assigned_count) if uid in quota_ids else None,
            }
        values[character] = {**{key: metrics[character][key] for key in fields},
                             'top50_ranked_distinct_players': len(players[character]),
                             **stats, 'player_coverage': by_player}

    unique_fields = ('valid_reports_all_characters', 'valid_reports_with_purchased_character',
                     'ranked_mode_verified_reports', 'ranked_identity_verified_reports', 'top50_ranked_reports')
    return {
        'source_hashes_checked': official['source_hashes_checked'],
        'report_scope': 'Canonical indexed reports with verified source SHA, including partials and opponents.',
        'rank_scope': official['rank_scope'],
        'counting_scope': 'Distinct replay ID per character; mirrors count once; quota assignment is official progress.',
        'ranked_mode_scope': 'Uncontested rank-match mode from verified metadata for a valid report ID.',
        'ranked_identity_scope': 'Rank mode plus matching account and report character evidence, without report conflicts.',
        'target_matches_per_character': official['target_matches_per_character'],
        'quota_player_limit': official['quota_player_limit'],
        'quota_matches_per_player': official['quota_matches_per_player'],
        'quota_scope': official['quota_scope'],
        'unique_replays': {**{key: unique[key] for key in unique_fields},
                           'verified_source_matches': official['unique_verified_source_replays'],
                           'quota_assigned_matches': official['unique_quota_selected_replays'],
                           'verified_matches_excluded_by_quota': official['unique_verified_replays_excluded_by_quota']},
        'characters': values,
    }


def coverage(root):
    root = Path(root).resolve()
    names = purchased_names(root)
    with CoverageSnapshot(root / 'ranked' / DB_NAME) as store:
        return counts(store, names)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Build archive root with derived/roster.json and ranked/')
    args = parser.parse_args()
    try:
        result = coverage(args.root)
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
