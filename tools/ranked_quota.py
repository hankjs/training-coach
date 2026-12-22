"""Deterministic per-character allocation of already qualified ranked replays."""

from collections import Counter, defaultdict, deque


MAX_PLAYERS_PER_CHARACTER = 50
MAX_MATCHES_PER_PLAYER = 10


def _options(matches):
    options = defaultdict(set)
    for replay, players in matches:
        options[replay].update(players)
    return options


def _augment(replay, options, assignment, owned, per_player):
    """Find a free player slot, reassigning already selected mirror games if needed."""
    pending = deque([replay])
    visited = {replay}
    parents = {}
    while pending:
        current = pending.popleft()
        for player in sorted(options[current], key=lambda uid: (len(owned[uid]), uid)):
            if player in parents:
                continue
            parents[player] = current
            if len(owned[player]) < per_player:
                # Trace the alternating path backwards from the free slot.
                while player is not None:
                    current = parents[player]
                    previous = assignment.get(current)
                    if previous is not None:
                        owned[previous].remove(current)
                    assignment[current] = player
                    owned[player].add(current)
                    player = previous
                return True
            for displaced in sorted(owned[player] - visited):
                visited.add(displaced)
                pending.append(displaced)
    return False


def _assign(options, cohort, per_player):
    options = {replay: players & cohort for replay, players in options.items()}
    assignment = {}
    owned = defaultdict(set)
    for replay in sorted(options, key=lambda rid: (len(options[rid]), rid)):
        _augment(replay, options, assignment, owned, per_player)
    return assignment


def assign_matches(matches, cohort, per_player=MAX_MATCHES_PER_PLAYER):
    """Maximum-cardinality replay-to-player matching for a fixed eligible cohort.

    The caller supplies qualified replay IDs and their eligible accounts. Each
    replay is selected at most once, and each account has at most per_player
    matches. Deterministic ordering favors fixed single-account games before
    mirrors; augmenting paths recover slots missed by a greedy mirror choice.
    """
    if type(per_player) is not int or per_player < 1:
        raise ValueError('Expected a positive integer match limit.')
    return _assign(_options(matches), set(cohort), per_player)


def _improving_swap(options, cohort, assignment, ranks, available, priority, per_player):
    """Try a deterministic one-account substitution only for a strict gain."""
    loads = Counter(assignment.values())
    exclusive = Counter(uid for replay, uid in assignment.items() if options[replay] & cohort == {uid})
    outgoing = sorted(cohort, key=lambda uid: (exclusive[uid], loads[uid], -ranks[uid], uid))
    for incoming in (uid for uid in priority if uid not in cohort and available[uid]):
        for removed in outgoing:
            # Removing a player necessarily loses at least their exclusively
            # assigned games. The new player can add at most their own capacity.
            if min(available[incoming], per_player) <= exclusive[removed]:
                continue
            replacement = (cohort - {removed}) | {incoming}
            trial = _assign(options, replacement, per_player)
            if len(trial) > len(assignment):
                return replacement, trial
    return None


def select_quota(matches, ranks, *, player_limit=MAX_PLAYERS_PER_CHARACTER,
                 per_player=MAX_MATCHES_PER_PLAYER):
    """Select up to player_limit distinct accounts with verified rank evidence.

    Multiple historical rank snapshots can establish more than player_limit
    accounts. Prefer actual distinct assignable games, then candidate games,
    the account's best evidenced rank and its ID. Zero-game accounts remain in
    the cohort when capacity permits. This is a sampling policy over observed
    accounts, not a reconstructed world leaderboard at a particular date.
    """
    if type(player_limit) is not int or player_limit < 1 or type(per_player) is not int or per_player < 1:
        raise ValueError('Expected positive integer quota limits.')
    options = {replay: players & ranks.keys() for replay, players in _options(matches).items()}
    available = Counter(uid for players in options.values() for uid in players)
    # Resolve mirror ownership across the observed historical accounts first,
    # so shared footage does not double its weight in the cohort priority.
    preliminary = (Counter(_assign(options, set(ranks), per_player).values())
                   if len(ranks) > player_limit else Counter())
    priority = sorted(ranks, key=lambda uid: (-preliminary[uid], -min(available[uid], per_player), ranks[uid], uid))
    cohort = set(priority[:player_limit])
    assignment = _assign(options, cohort, per_player)
    # The unrestricted matching can split mirrors across two historical
    # accounts even when admitting both adds fewer games than a third account.
    # Improve this initial cohort until no one-account substitution helps.
    while len(ranks) > player_limit and len(assignment) < player_limit * per_player:
        improved = _improving_swap(options, cohort, assignment, ranks, available, priority, per_player)
        if improved is None:
            break
        cohort, assignment = improved
    return [uid for uid in priority if uid in cohort], assignment
