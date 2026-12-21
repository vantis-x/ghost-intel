"""Hide where an option sat on the user's screen from the model.

The model gets the options in a fresh random order that has nothing to do with the order the user was shown, under neutral
letters (not A B C D, which look like a ranking). Its answers come back as letters and are mapped back here.
The same order is used for predict and learn of one pick, so "option K" means the same thing in both. Seeded by pick_id,
so a retry of the same pick sees the same letters (and the model cache still works).
"""
import hashlib, random

LABELS = ("K", "R", "T", "M")


def order_for(pick_id, options):
    """perm[j] = the shown index of the option listed j-th (and labelled LABELS[j])."""
    seed = pick_id or hashlib.sha1("|".join(options).encode("utf-8", "replace")).hexdigest()
    rng = random.Random("blind|%s" % seed)
    perm = list(range(len(options)))
    rng.shuffle(perm)
    return perm


def label_of(perm, shown_index):
    return LABELS[perm.index(shown_index)]


def shown_index_of(perm, label):
    """label -> shown index; None if the label is not one of ours."""
    label = (str(label) if label is not None else "").strip().upper()
    if label not in LABELS[:len(perm)]:
        return None
    return perm[LABELS.index(label)]
