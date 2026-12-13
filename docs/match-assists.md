# Goal assists on save import

The importer reads recent reports from match_stats_cfg.dat and older highlights from .apm members of the save. It keeps one optional FM person ID on the existing goal row, goals.assist_uid. The archive's normal table check adds this nullable column to existing databases. No replay, frame, commentary, new fixture or new match report is stored by this feature.

A null value means unknown or unassisted. Use match_players.assists for a player's published match total. Counting the links can understate that total.

## Matching

The reader checks the roster totals for goals and assists against 53-byte event records. Codes 36 and 37 link to a credited goal (1 or 3) on the same side at the same tick, minute and added time. An unmatched provider, including one credited on an own goal, does not get assigned to a different goal.

Recent reports resolve people through the current save. Older clips use their embedded person and team references. The date comes from the packed middle field in the filename. The importer checks all credited scorers, sides, minutes and added times against the fixture. It skips ambiguous same-minute goals, conflicting providers and incomplete evidence.

Repeated imports only fill empty links, even for fixtures already stored. If a rewritten goal changes identity the old link is cleared. A disappearing replay alone never clears a link. The import counter "assists added" measures newly preserved links.

## Retention

Each tested .apm filename ends in a goal tick. Multiple clips can refer to one fixture and a single clip can contain the event list for the whole game. Matching the filename to an award record does not imply the goal won an award. Treat the clips as selective coverage. Processing saves regularly is the best protection against losing rolling reports.
