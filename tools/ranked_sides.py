"""Check same-replay round scores against explicit slots without assigning mirror credit."""
import argparse
from collections import Counter
from pathlib import Path

from .archive_io import encode, save
from .ranked_decisions import checked_track, clips, require, selected_tracks
from .ranked_inventory import integer, page_values
from .ranked_store import dictionaries, player_id, SFSTATS_CHARACTERS


def score_pair(raw, rid):
    """Resolve only a unique, finished best-of-three with complementary round codes."""
    games, watches = [], []
    for item in dictionaries(page_values(raw)):
        if item.get('replayId') == rid and item.get('players'):
            watches.append(item)
        if isinstance(item.get('games'), list):
            for game in item['games']:
                if isinstance(game, dict) and game.get('replayId') == rid:
                    games.append((item, game))
    if not games:
        return None
    require(len(games) == len(watches) == 1, 'ambiguous game or watch page')
    match, game = games[0]
    watch = watches[0]
    require(integer(match.get('battleTypeId')) == 1 and isinstance(game.get('playedAt'), str)
            and game['playedAt'] and watch.get('playedAt') == game['playedAt'], 'mode or timestamp mismatch')
    for entry in (watch, game):
        if 'battleTypeId' in entry:
            require(integer(entry['battleTypeId']) == 1, 'contradictory match type')
    if 'capture' in watch:
        capture = watch['capture']
        require(isinstance(capture, dict) and capture.get('status') == 'ready'
                and capture.get('replayId', rid) == rid, 'contradictory capture')
        if 'initialJob' in watch and 'jobId' in capture:
            require(capture['jobId'] and capture['jobId'] == watch['initialJob'].get('id'), 'capture job mismatch')
    n = integer(game.get('rounds'))
    require(n in (2, 3), 'invalid round count')
    accounts = [player_id(match[k]['fighterId']) for k in ('a', 'b')]
    scores = [integer(game.get(k + 'Rounds')) for k in ('a', 'b')]
    require(all(accounts) and len(set(accounts)) == 2 and None not in scores
            and sorted(scores) == [n - 2, 2] and game.get('winner') == 'ab'[scores.index(2)],
            'invalid participants or winner')
    players = watch['players']
    require(isinstance(players, list) and len(players) == 2
            and {integer(p['side']) for p in players} == {1, 2}, 'invalid slots')
    players = sorted(players, key=lambda p: p['side'])
    codes = [p['rounds'] for p in players]
    require(all(isinstance(row, list) and len(row) == n for row in codes), 'round count mismatch')
    wins = [0, 0]
    for i, pair in enumerate(zip(*codes)):
        require(all(integer(code) in (0, 1, 2, 3, 5, 6, 7, 8) for code in pair)
                and pair.count(0) == 1, 'unknown or ambiguous round result')
        wins[0 if pair[0] else 1] += 1
        require(max(wins) < 2 or i == n - 1, 'played past match end')
    require(sorted(wins) == sorted(scores), 'round score mismatch')
    result = {}
    for i, uid in enumerate(accounts):
        idx = wins.index(scores[i])
        char = integer(game.get('ab'[i] + 'CharacterId'), 1)
        require(char in SFSTATS_CHARACTERS and char == integer(players[idx]['characterId']),
                'score and character disagree')
        if 'fighterId' in players[idx]:
            require(player_id(players[idx]['fighterId']) == uid, 'explicit fighter disagrees with score')
        result[uid] = dict(side=idx + 1, character=SFSTATS_CHARACTERS[char], rounds=codes[idx], wins=wins[idx])
    return result


def run(root):
    rows, counts = [], Counter()
    assignments, tracks, parser_sha = selected_tracks(root)
    for track in tracks:
        rid, sha, _, track_hash, *_ = track
        doc, raw = checked_track(track, assignments[rid], parser_sha)
        refs = [(ref['character'], ref['account'], ref['side']) for ref in assignments[rid]]
        pairs = score_pair(raw, rid)
        if not pairs:
            require(all(side in (1, 2) for _, _, side in refs), 'missing mirror evidence')
            counts['no_set'] += 1
            continue
        people = doc['identity']['players']
        require(len(people) == 2 and all(
            integer(people[pair['side'] - 1]['side']) == pair['side']
            and SFSTATS_CHARACTERS[people[pair['side'] - 1]['source_character_id']] == pair['character']
            and len(doc['observations']['timeline']['source']['rounds']) == len(pair['rounds'])
            for pair in pairs.values()), 'source participants or rounds disagree')
        counts['paired_replays'] += 1
        row = dict(replay_id=rid, source_sha256=sha, track_sha256=track_hash, comparisons=[])
        for char, uid, side in refs:
            require(uid in pairs, 'assigned account not in match')
            evidence = pairs[uid]
            require(evidence['character'] == char, 'account character conflict')
            candidate = evidence['side']
            item = dict(account=uid, recorded_side=side, score_evidence=evidence)
            if side is not None:
                require(integer(side) == candidate, 'score and recorded slot disagree')
                counts['known_agreements'] += 1
            else:
                require(all(p['character'] == char for p in pairs.values()), 'not a verified mirror source')
                _, samples = clips(doc, [dict(character=char, account=uid, side=candidate)])
                item['candidate_clips'] = [s for s in samples if s['actor_side'] == candidate
                                           and (s['kind'].startswith('action_') or s['kind'] == 'combo_source_candidate')]
                counts['mirror_candidates'] += 1
                counts['candidate_clips'] += len(item['candidate_clips'])
            row['comparisons'].append(item)
        rows.append(row)
    return dict(scope='Same-page score inference only. Does not assign a player side or add quota credit.',
                counts=dict(counts), evidence=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = run(args.root)
    save(args.output, encode(report).encode())
    print(report['counts'])
