"""Keep existing career provenance across manual edits without changing the API shape."""
from collections import defaultdict


IDENTITY = ('workplace', 'role', 'start', 'end', 'ongoing')
ANCHORS = (
    ('workplace', 'role', 'start'),
    ('workplace', 'start', 'end'),
    ('role', 'start', 'end'),
    ('workplace', 'role'),
    ('workplace', 'start'),
    ('start', 'end'),
)


def preserve_career_metadata(previous, updated):
    old_open = set(range(len(previous)))
    new_open = set(range(len(updated)))

    def keep(old_index, new_index):
        for field in ('source', 'verified'):
            updated[new_index][field] = previous[old_index][field]
        old_open.remove(old_index)
        new_open.remove(new_index)

    def index_by(rows, indexes, fields):
        result = defaultdict(list)
        for i in sorted(indexes):
            result[tuple(rows[i][field] for field in fields)].append(i)
        return result

    # Match unchanged records first, even if reordered. For duplicates, respect the
    # submitted provenance when it still matches one of the stored counterparts.
    by_old = index_by(previous, old_open, IDENTITY)
    for identity, new_indexes in index_by(updated, new_open, IDENTITY).items():
        old_indexes = by_old[identity]
        for j in new_indexes:
            match = next((i for i in old_indexes if all(
                previous[i][field] == updated[j][field] for field in ('source', 'verified')
            )), None)
            if match is not None:
                old_indexes.remove(match)
                keep(match, j)
        for i, j in zip(old_indexes, (j for j in new_indexes if j in new_open)):
            keep(i, j)

    # A row has no public ID. Only carry metadata to a unique, recognizable edit;
    # leave ambiguous replacements with their supplied metadata rather than guessing.
    for fields in ANCHORS:
        by_old = index_by(previous, old_open, fields)
        for anchor, new_indexes in index_by(updated, new_open, fields).items():
            old_indexes = by_old[anchor]
            if len(old_indexes) == len(new_indexes) == 1:
                keep(old_indexes[0], new_indexes[0])
