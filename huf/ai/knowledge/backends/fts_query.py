"""FTS5 query building and fusion weights for the sqlite_hybrid backend.

Every term is emitted as a quoted FTS5 string, so operator words (AND, OR, NOT, NEAR) and
punctuation can never become query syntax. The result is always a valid MATCH expression:
a query with no usable tokens yields ``'""'``, which matches nothing, so the vector leg
still answers.
"""

import re

# Weighted reciprocal-rank fusion: the semantic leg is trusted more than the keyword leg,
# which is noisy on paraphrased questions (equal weights gave 4/12 top-1 vs 11/12 vector-only).
VECTOR_RRF_WEIGHT = 2.0
KEYWORD_RRF_WEIGHT = 1.0

MAX_FTS_TERMS = 32
MAX_TERM_LEN = 64
EMPTY_MATCH = '""'

STOPWORDS = frozenset(
	"a an the i me my we our you your it its is are was were be been am do does did to of for in on at by "
	"and or but if so as with from about into than then that this these those there what when where which "
	"who whom how why can could will would should shall may might have has had not no any some them they "
	"he she his her us".split()
)

_TOKEN = re.compile(r"\w+", re.UNICODE)


def _tokens(query) -> list[str]:
	seen: set[str] = set()
	out: list[str] = []
	for tok in _TOKEN.findall(str(query or "")):
		tok = tok[:MAX_TERM_LEN]
		key = tok.lower()
		if key not in seen:
			seen.add(key)
			out.append(tok)
	return out


def build_fts_query(query) -> str:
	"""Return a safe FTS5 MATCH expression OR-ing the content words of ``query``."""
	tokens = _tokens(query)
	content = [t for t in tokens if t.lower() not in STOPWORDS]
	terms = (content or tokens)[:MAX_FTS_TERMS]
	if not terms:
		return EMPTY_MATCH
	return " OR ".join(f'"{t}"' for t in terms)
