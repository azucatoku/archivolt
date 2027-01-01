"""The kinds of relation and what is said of a judgment: the only place that holds them; relation_graph/ reads them here too.
READ is the work that was read, OTHER the one it bears on. The eight kinds are the owner's (charter/competency_questions.md)."""

# in the order and the words in which the models are shown them
KINDS = {
    "uses": "READ itself says that it takes over a method, tool, data set, question set or measure of OTHER and works with it, unchanged or adapted.",
    "measures": "READ itself ran OTHER's method, system or resource in a test of its own and reports how it did (as a baseline, a rival or a case).",
    "supports": "A result of READ, gained by a test or study of its own, points the same way as OTHER's statement, on a task and a measure close enough to compare.",
    "goes_against": "A result of READ, gained by a test or study of its own, points the other way than OTHER's statement, on a task and a measure close enough to compare.",
    "narrows": "OTHER's statement stays standing, but READ shows by a result or a worked case a condition (kind of question, data, model, size, cost) under which it does not hold or holds much less.",
    "questions_measure": "READ shows, by a test or a worked case, that the very kind of measure or way of judging behind OTHER's result can mislead. That such a doubt could be raised is not enough.",
    "fills_gap": "OTHER's text names one particular thing as missing, untested or future work, and READ delivers just that thing and shows a result for it. A general wish (better tools, more evaluation) or a proposal without a result is none.",
    "misdescribes": "READ says of OTHER something that OTHER's text contradicts, so that a reader would take away a wrong result, number, method or purpose. Leaving out detail, loose wording and simplification are none.",
}
ORDER = ("misdescribes", "goes_against", "supports", "questions_measure", "narrows", "fills_gap", "measures", "uses")
NONE = "none"
LIST = "\n".join(f"- {k}: {v}" for k, v in KINDS.items()) + (
    "\n- none: none of these fits, or the two do not bear on each other. A step, check, idea or detail of READ that could merely "
    f"be used beside OTHER is none.\nWhen two kinds fit, take the first that fits in this order: {', '.join(ORDER)}.")

WHOLE_WORK = ("measures", "uses")               # these may go to a work as a whole; the others speak to one statement
COMPARED = ("supports", "goes_against")         # these need results that can be set side by side (charter, point 5)
CONTESTED = ("supports", "goes_against", "narrows", "questions_measure")    # what the contested questions are drawn from

CONFIRMED, NOT_CONFIRMED, REJECTED = "confirmed", "not_confirmed", "rejected"
