"""A project-local contradiction check. Never promotes prose into a ledger fact."""
import re
from datetime import date
from memory import MAX_FILE

ENTRY = re.compile(r'(\d{4}-\d\d-\d\d)\s+(?:已确认|已生效|已验收|正式采用|已上线|approved|confirmed)\s*[:：]?\s*([^=:：]+?)\s*[=:：]\s*(.+?)\s*[。]?',re.I)
EFFECTIVE = re.compile(r'(?:自|从)?(\d{4}-\d\d-\d\d)(?:起|日起)?\s*(?:正式)?生效')
CANCEL = re.compile(r'(\d{4}-\d\d-\d\d)\s*(?:正式)?撤销(?:该|本)决定[，,](?:明确)?恢复原(.+?)(?:方案)?[。.]?')
EXCEPTION = re.compile(r'(?:只|仅)适用(?:于)?([^，,。]+)[，,]([^，,。]+?)(?:价格|标准|费用)?不变[。.]?')

def valid_day(s):
    try:
        return date.fromisoformat(s).isoformat()==s
    except ValueError:
        return False

def blocks(doc, registered):
    """Keep dispositions local to a single entry. Never join different files."""
    current = None
    for line in doc.splitlines():
        line = line.strip()
        if not line:
            continue
        match = ENTRY.fullmatch(line)
        if match or line.startswith('#'):
            if current:
                yield current
            current = (*match.groups(),[]) if match and line not in registered else None
        elif current:
            current[-1].append(line)
    if current:
        yield current

def index(ledger):
    quotes = {}
    for row in ledger.rows:
        quotes.setdefault(row['source'],set()).add(row['quote'])
    out = {}
    for path in ledger.scope:
        doc = ledger.m.read(path,limit=MAX_FILE,checked_files=ledger.scope)['text']
        for start,key,value,notes in blocks(doc,quotes.get(path,())):
            out.setdefault(key,[]).append((start,value,notes))
    return out

def conflicts(ledger,key,when,rows):
    if not hasattr(ledger,'_decisions'):
        ledger._decisions = index(ledger)
    latest = max(r['from'] for r in rows)
    official = rows[0]['value']+rows[0]['unit']
    for issued,value,notes in ledger._decisions.get(key,()):
        if value==official or not valid_day(issued) or issued>when:
            continue
        starts = [m[1] for line in notes if (m:=EFFECTIVE.match(line)) and valid_day(m[1])]
        effective = starts[0] if len(starts)==1 else issued
        if effective>when or effective<latest:
            continue
        if len(notes)==1:
            m = CANCEL.fullmatch(notes[0])
            if m and valid_day(m[1]) and issued<=m[1]<=when and m[2]==official:
                continue
            m = EXCEPTION.fullmatch(notes[0])
            if m and m[1]!=m[2]:
                # Preserve only a scope explicitly named as unchanged in
                # the decision AND positively identified by the old source.
                if all(any(re.match(r'^(?:仅|只)?适用(?:于)?([^，。；,;]+)',line) and
                           m[2] in re.split('[，。；,;]',line)[0] and m[1] not in line
                           for line in ledger.m.read(r['source'],limit=MAX_FILE,
                               checked_files=ledger.scope)['text'].splitlines()) for r in rows):
                    continue
        return True
    return False
