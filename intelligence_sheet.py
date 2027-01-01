"""Read cached fundamental research only; never call NSE/BSE or cloud inference in reporting."""
import logging
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
import fundamental_intelligence as fi

HEADERS = ('Stock', 'Document type', 'Filing date', 'Exchange', 'Research status', 'Topic',
           'Research question', 'Management answer / summary', 'Evidence quote', 'PDF page',
           'Source URL', 'Checked / analyzed (UTC)', 'Model / detail')
WIDTHS = (15, 23, 15, 12, 31, 24, 46, 66, 65, 12, 40, 27, 48)


def rows(data, model, symbols):
    docs = sorted(data['documents'].values(), key=lambda d: (d['symbol'], d['filed'], d['kind']), reverse=True)
    seen = set()
    for doc in docs:
        symbol, kind, filed = (doc[k] for k in ('symbol', 'kind', 'filed'))
        key = fi.analysis_key(doc, model)
        # Cross-exchange identical bytes are analyzed once per symbol/model.
        if doc.get('sha256'):
            if key in seen:
                continue
            seen.add(key)
        source = doc.get('source_url') or doc['url']
        a = data['analyses'].get(key) if doc.get('sha256') else None
        base = [symbol, kind, filed, doc['exchange']]
        if a:
            status = 'Evidence found' if a['insights'] else 'No verified insights extracted'
            detail = f"{a['model']} | {a.get('provider', fi.PROVIDER)}; text pages {a['text_pages']}/{a['page_count']}; rejected rows {a['rejected']}"
            usage = a.get('usage', {})
            if 'total_tokens' in usage:
                detail += f"; {usage['total_tokens']} tokens (completed chunks)"
            if a['text_pages'] < a['page_count'] or a['rejected']:
                status += ' (partial)'
            for item in a['insights'] or [{}]:
                yield base + [status, item.get('topic'), item.get('question'), item.get('answer'),
                              item.get('quote'), item.get('page'), source, a['analyzed'], detail]
        else:
            if doc.get('sha256'):
                error = doc.get('analysis_errors', {}).get(model)
                status = 'Analysis failed' if error else 'Analysis pending for configured model'
                detail = f'{model} | Groq | {error}' if error else f'{model} | Groq'
            else:
                status, detail = doc['status'], doc.get('error')
            yield base + [status, None, None, None, None, None, source, doc.get('downloaded'), detail]
    for symbol in sorted(set(symbols) | {k.split('|')[0] for k in data['checks']}):
        for ex in ('NSE', 'BSE'):
            c = data['checks'].get(symbol + '|' + ex, {})
            detail = (f"Queried {c.get('queried_from', c.get('from'))} to {c.get('to')}; "
                      f"{c.get('count', 0)} matching records in last query" if c else 'Run intelligence to check filings')
            yield [symbol, 'Exchange coverage', None, ex, c.get('status', 'Not checked'),
                   None, None, None, None, None, None, c.get('checked'), detail]


def build(wb, config, cache_root=fi.CACHE):
    ws = wb.create_sheet('Intelligence', min(2, len(wb.sheetnames)))
    ws.append(['Fundamental Intelligence — optional filing research, not a technical signal'])
    ws.append(['Read source quotes and original PDF. Coverage rows show last exchange check; missing insight is not proof of non-disclosure. Filter Stock / Topic; refresh report after intelligence run.'])
    ws.append(list(HEADERS))
    for c in ws[3]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1F4E79')
        c.alignment = Alignment(wrap_text=True, vertical='center')
    ws.row_dimensions[3].height = 30
    try:
        data = fi.read_cache(cache_root)
        model = fi.configured_model(config)
        ws['A2'] = f"Groq cloud model: {model}. Read source quotes and original PDF; missing insight is not proof of non-disclosure. Filter Stock / Topic; refresh report after intelligence run."
        result = list(rows(data, model, fi.selected(config)))
    except Exception as e:
        logging.getLogger(__name__).warning('Intelligence cache unavailable: %s', e)
        result = [[None, 'Coverage', None, None, 'Cache unavailable', None, None, None, None, None, None, None, str(e)[:300]]]
    if not result:
        result = [[None, 'Coverage', None, None, 'Not checked', None, None, None, None, None, None, None, 'Run intelligence with selected stocks']]
    for row in result:
        # Model/filing content must never become executable Excel formulas.
        r = ws.max_row + 1
        for i, value in enumerate(row, 1):
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
            c = ws.cell(r, i, value)
            if isinstance(value, str):
                c.data_type = 's'
            c.alignment = Alignment(wrap_text=True, vertical='top')
            if i == 11 and value and fi.valid_url(value):
                c.hyperlink = value
                c.font = Font(color='0563C1', underline='single')
        ws.row_dimensions[r].height = 86 if row[7] else 45
    for i, width in enumerate(WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    for i in (1, 2):
        ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=len(HEADERS))
        ws.cell(i, 1).alignment = Alignment(wrap_text=True)
    ws.row_dimensions[2].height = 36
    ws.freeze_panes = 'B4'
    ws.auto_filter.ref = f'A3:M{ws.max_row}'
    return ws
