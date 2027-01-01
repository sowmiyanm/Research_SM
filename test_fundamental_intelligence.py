"""Offline fixtures exercise the filing research flow; no paid data/model needed."""
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import Workbook, load_workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
import fundamental_intelligence as fi
import intelligence_sheet as sheet
import report_help
from web_viewer import sheet_payload


DOC = dict(symbol='TEST', kind='Concall transcript', filed='2026-11-10',
           url='https://nsearchives.nseindia.in/corporate/test.pdf', exchange='NSE', subject='Earnings call transcript')
TEXT = 'What is revenue guidance? Management expects revenue growth of 12 percent in FY27. This is an illustrative test document.'
INSIGHT = dict(topic='Analyst Q&A', question='What is revenue guidance?', answer='Management expects 12 percent growth in FY27.',
               quote='Management expects revenue growth of 12 percent in FY27.', page=1)


def fixture_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(('BT /F1 11 Tf 40 750 Td (' + TEXT + ' ' + TEXT + ') Tj ET').encode())
    page[NameObject('/Contents')] = writer._add_object(stream)
    f = io.BytesIO(); writer.write(f); return f.getvalue()


class FilingResearch(unittest.TestCase):
    def test_exchange_normalizers_and_filter(self):
        nse = [{'symbol':'TEST','an_dt':'10-Nov-2026 14:00:00','desc':'Analysts/Institutional Investor Meet/Con. Call Updates',
                'attchmntText':'Transcript of earnings call', 'attchmntFile':DOC['url']},
               {'symbol':'OTHER','desc':'Investor presentation','an_dt':'10-Nov-2026','attchmntFile':DOC['url']},
               {'symbol':'TEST','desc':'Earnings call invitation','an_dt':'10-Nov-2026','attchmntFile':DOC['url']}]
        self.assertEqual([d['kind'] for d in fi.normalize_nse(nse,'TEST')], ['Concall transcript'])
        bse = [{'SCRIP_CD':123456,'NEWS_DT':'2026-11-10T14:30:00','HEADLINE':'Investor Presentation','ATTACHMENTNAME':'abc.pdf'}]
        self.assertEqual(fi.normalize_bse(bse,'TEST','123456')[0]['filed'],'2026-11-10')
        self.assertEqual(fi.normalize_bse(bse,'TEST','111111'),[])
        self.assertFalse(fi.valid_url('https://www.bseindia.com.evil.test/abc.pdf'))
        self.assertFalse(fi.valid_url('javascript:alert(1)'))

    def test_evidence_and_real_pdf_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'fixture.pdf'; p.write_bytes(fixture_pdf())
            pages = fi.pdf_pages(p)
            self.assertIn(TEXT, pages[1])
            call = Mock(return_value={'insights':[INSIGHT, dict(INSIGHT, quote='fabricated source passage not in PDF'),
                                                    dict(INSIGHT, page=2), dict(INSIGHT, question='Invented analyst question?')]})
            a = fi.analyze(DOC,p,'fixture',call)
            self.assertEqual(a['insights'],[INSIGHT]); self.assertEqual(a['rejected'],3)
            self.assertEqual(a['text_pages'],1)
        # all nonblank pages processed, with order and page numbers intact
        chunks = list(fi.chunks({1:'x'*10000,2:'after'},limit=9000))
        self.assertEqual([p for c in chunks for p in c], [1,1,2])

    def test_cache_failure_dedup_incremental_and_viewer(self):
        with tempfile.TemporaryDirectory() as td:
            data = fi.read_cache(td); ex = Mock()
            bse = dict(DOC, exchange='BSE', url='https://www.bseindia.com/xml-data/corpfiling/AttachLive/abc.pdf')
            ex.nse_list.return_value = [DOC]
            ex.bse_list.return_value = [bse]
            ex.download.side_effect = lambda d: (fixture_pdf_bytes, d['url'])
            start,end = date(2025,10,1),date(2026,12,1)
            fi.discover(data,ex,['TEST'],{'TEST':'123456'},start,end,td)
            self.assertEqual(len(data['documents']),2)
            fi.discover(data,ex,['TEST'],{'TEST':'123456'},start,date(2026,12,2),td)
            self.assertEqual(ex.nse_list.call_args.args[1],date(2026,11,24))
            self.assertEqual(len(data['documents']),2)
            with patch('fundamental_intelligence.analyze', side_effect=lambda d,p,m,**kw: fi_analyze(d,p,m,lambda *args: {'insights':[INSIGHT]},**kw)) as model:
                fi.process(data,ex,['TEST'],'fixture',td,start,10)
                self.assertEqual(model.call_count,1)
                fi.process(data,ex,['TEST'],'fixture',td,start,10)
                self.assertEqual(model.call_count,1)
                self.assertEqual(ex.download.call_count,2)
            self.assertEqual(len(fi.read_cache(td)['analyses']),1)
            ex.nse_list.side_effect = RuntimeError('HTTP 403')
            fi.discover(data,ex,['TEST'],{},start,end,td)
            self.assertIn('failed', data['checks']['TEST|NSE']['status'])
            self.assertIn('Not configured',data['checks']['TEST|BSE']['status'])
            # Untrusted model text must remain a literal string in the workbook.
            list(data['analyses'].values())[0]['insights'][0]['answer'] = '=1+1'
            fi.save_cache(data,td)
            wb = Workbook()
            with patch('fundamental_intelligence.selected',return_value=['TEST']):
                ws=sheet.build(wb,{'intelligence':{'model':'fixture'}},td)
            report_help.add_help(wb)
            output=Path(td)/'test.xlsx';wb.save(output);wb.close()
            wb=load_workbook(output);ws=wb['Intelligence'];payload=sheet_payload(ws)
            self.assertEqual(payload['headerRow'],3)
            self.assertEqual(ws['H4'].value,'=1+1');self.assertEqual(ws['H4'].data_type,'s')
            self.assertTrue(ws['K4'].hyperlink);self.assertIn('paraphrase',payload['metricHelp']['3']['7'])
            self.assertEqual(len([r for r in payload['data'] if r['values'][4]=='Evidence found']),1)
            self.assertTrue(any('Check failed' in str(r['values'][4]) for r in payload['data']))
            wb.close()

    def test_download_only_and_model_failure_do_not_erase_cache(self):
        with tempfile.TemporaryDirectory() as td:
            data=fi.read_cache(td); data['documents'][fi.document_key(DOC)]={**DOC,'status':'Pending download'}
            ex=Mock();ex.download.return_value=(fixture_pdf_bytes,DOC['url'])
            fi.process(data,ex,['TEST'],'fixture',td,date(2026,1,1),10,True)
            doc=next(iter(data['documents'].values()))
            self.assertEqual(doc['status'],'Downloaded; analysis pending')
            with patch('fundamental_intelligence.analyze',side_effect=ValueError('invalid model JSON')):
                fi.process(data,ex,['TEST'],'fixture',td,date(2026,1,1),10)
            self.assertEqual(doc['status'],'Analysis failed');self.assertEqual(ex.download.call_count,1)
            self.assertTrue((Path(td)/(doc['sha256']+'.pdf')).exists())



def stream_lines(result, reason='stop'):
    content = json.dumps(result)
    midpoint = len(content) // 2
    packets = [{'message': {'content': content[:midpoint]}, 'done': False},
               {'message': {'content': content[midpoint:]}, 'done': False},
               {'message': {'content': ''}, 'done': True, 'done_reason': reason}]
    return [json.dumps(packet).encode('utf-8') for packet in packets]


class InferenceResilience(unittest.TestCase):
    @patch('requests.post')
    def test_stream_requires_final_completion_and_rejects_truncation(self, post):
        response = post.return_value
        response.iter_lines.return_value = stream_lines({'insights': [INSIGHT]})[:-1]
        with self.assertRaisesRegex(ValueError, 'before completion'):
            fi.ollama_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})
        response.iter_lines.return_value = stream_lines({'insights': [INSIGHT]}, 'length')
        with self.assertRaisesRegex(ValueError, 'token limit'):
            fi.ollama_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})
        self.assertEqual(response.close.call_count, 2)

    def test_resume_completed_chunks_after_timeout(self):
        # Two distinct pages; force separate chunks by exceeding the character budget.
        pages = {1: TEXT + ' ' + 'x'*900, 2: TEXT + ' ' + 'y'*900}
        settings = fi.inference_settings({'intelligence': {'inference': {'chunk_chars':1000}}})
        doc = dict(DOC, sha256='fixture-content')
        with tempfile.TemporaryDirectory() as td, patch.object(fi, 'pdf_pages', return_value=pages):
            first = Mock(side_effect=[{'insights':[INSIGHT]}, TimeoutError('read timed out')])
            with self.assertRaisesRegex(RuntimeError, 'chunk 2/.*read timed out'):
                fi.analyze(doc, Path(td)/'test.pdf', 'fixture', first, settings, td)
            self.assertEqual(first.call_count,2)
            self.assertEqual(len(list(Path(td).glob('*.json'))),1)
            # Changing only read timeout must reuse past completed work.
            other_timeout = {**settings,'read_timeout_seconds':1200}
            retry = Mock(return_value={'insights':[]})
            result = fi.analyze(doc, Path(td)/'test.pdf', 'fixture', retry, other_timeout, td)
            self.assertEqual(retry.call_count,result['chunk_count']-1)
            self.assertEqual(result['insights'],[INSIGHT])
            again = Mock(return_value={'insights':[]})
            fi.analyze(doc, Path(td)/'test.pdf', 'fixture', again, other_timeout, td)
            again.assert_not_called()
            # Generation changes must not reuse checkpoint output.
            new_settings = {**other_timeout,'num_predict':1200}
            changed = Mock(return_value={'insights':[]})
            fi.analyze(doc, Path(td)/'test.pdf', 'fixture', changed, new_settings, td)
            self.assertEqual(changed.call_count,result['chunk_count'])
            other_model = Mock(return_value={'insights':[]})
            fi.analyze(doc, Path(td)/'test.pdf', 'other', other_model, other_timeout, td)
            self.assertEqual(other_model.call_count,result['chunk_count'])

    def test_bounded_run_pauses_and_reuses_checkpoint(self):
        settings = fi.inference_settings({'intelligence':{'inference':{'chunk_chars':1000}}})
        pages = {1: TEXT + 'x'*900, 2: TEXT + 'y'*900}
        with tempfile.TemporaryDirectory() as td, patch.object(fi,'pdf_pages',return_value=pages):
            data=fi.read_cache(td);ex=Mock();ex.download.return_value=(fixture_pdf_bytes,DOC['url'])
            data['documents'][fi.document_key(DOC)]={**DOC,'status':'Pending download'}
            with patch.object(fi,'ollama_call',return_value={'insights':[INSIGHT]}) as call:
                fi.process(data,ex,['TEST'],'fixture',td,date(2026,1,1),1,settings=settings,max_chunks=1)
                self.assertEqual(call.call_count,1)
                self.assertFalse(data['analyses'])
                doc=next(iter(data['documents'].values()))
                self.assertEqual(doc['status'],'Downloaded; analysis pending')
                self.assertNotIn('error',doc)
                fi.process(data,ex,['TEST'],'fixture',td,date(2026,1,1),1,settings=settings)
                self.assertEqual(call.call_count,len(list(fi.chunks(pages,limit=1000))))
                self.assertEqual(len(data['analyses']),1)
                self.assertEqual(ex.download.call_count,1)

    def test_config_validates_sensible_ranges(self):
        self.assertEqual(fi.inference_settings()['read_timeout_seconds'],900)
        with self.assertRaisesRegex(ValueError,'chunk_chars'):
            fi.inference_settings({'intelligence':{'inference':{'chunk_chars':500}}})
        with self.assertRaisesRegex(ValueError,'smaller than num_ctx'):
            fi.inference_settings({'intelligence':{'inference':{'num_ctx':2048,'num_predict':2048}}})

    def test_duplicate_failure_not_retried_in_same_run(self):
        with tempfile.TemporaryDirectory() as td:
            data=fi.read_cache(td); ex=Mock()
            for source in (DOC,dict(DOC,exchange='BSE',url='https://www.bseindia.com/test.pdf')):
                data['documents'][fi.document_key(source)]={**source,'status':'Pending download'}
            ex.download.side_effect=lambda d:(fixture_pdf_bytes,d['url'])
            with patch.object(fi,'analyze',side_effect=TimeoutError('read timed out')) as a:
                fi.process(data,ex,['TEST'],'fixture',td,date(2026,1,1),10)
                self.assertEqual(a.call_count,1)
            self.assertTrue(all(d['status']=='Analysis failed' for d in data['documents'].values()))


class ModelConfiguration(unittest.TestCase):
    def test_default_config_and_override(self):
        config = json.loads((fi.HERE / 'config.json').read_text(encoding='utf-8'))
        self.assertEqual(fi.configured_model({}), 'qwen3:4b')
        self.assertEqual(fi.configured_model(config), 'qwen3:4b')
        self.assertEqual(fi.configured_model({'intelligence': {'model': 'other:7b'}}), 'other:7b')
        self.assertEqual(fi.configured_model(config, 'other:7b'), 'other:7b')
        with self.assertRaises(ValueError):
            fi.configured_model(config, ' ')

    @patch('requests.post')
    @patch('requests.get')
    def test_check_model_uses_selected_tag_and_real_request_format(self, get, post):
        get.return_value.json.return_value = {'models': [{'name': 'other:7b'}]}
        evidence = dict(INSIGHT, topic='Revenue/profit guidance',
                        quote='We expect revenue growth of 12 percent in FY27.')
        post.return_value.iter_lines.return_value = stream_lines({'insights': [evidence]})
        with patch.object(fi, 'read_cache') as cache, patch.object(fi, 'discover') as discover:
            self.assertEqual(fi.main(['--model', 'other:7b', '--check-model']), 0)
            cache.assert_not_called()
            discover.assert_not_called()
        get.assert_called_once_with(fi.OLLAMA_URL + '/api/tags', timeout=5)
        self.assertEqual(post.call_args.args[0], fi.OLLAMA_URL + '/api/chat')
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['model'], 'other:7b')
        self.assertEqual(payload['format'], fi.SCHEMA)
        self.assertTrue(payload['stream'])
        self.assertTrue(post.call_args.kwargs['stream'])
        self.assertEqual(post.call_args.kwargs['timeout'], (10, 900))
        self.assertEqual(payload['options']['num_ctx'], 4096)

    @patch('requests.post')
    @patch('requests.get')
    def test_check_model_rejects_missing_or_invalid_outputs(self, get, post):
        get.return_value.json.return_value = {'models': []}
        self.assertEqual(fi.main(['--check-model']), 1)
        post.assert_not_called()
        get.return_value.json.return_value = {'models': [{'name': 'qwen3:4b'}]}
        post.return_value.iter_lines.return_value = stream_lines({'insights': []})
        self.assertEqual(fi.main(['--check-model']), 1)

    def test_model_switch_reuses_pdf_but_separates_insights_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            data = fi.read_cache(td)
            data['documents'][fi.document_key(DOC)] = {**DOC, 'status': 'Pending download'}
            ex = Mock()
            ex.download.return_value = (fixture_pdf_bytes, DOC['url'])
            with patch.object(fi, 'analyze', side_effect=lambda d,p,m,**kw: fi_analyze(
                    d,p,m,lambda *args: {'insights':[INSIGHT]},**kw)) as analyze:
                for model in ('qwen3:4b', 'other:7b', 'qwen3:4b'):
                    fi.process(data, ex, ['TEST'], model, td, date(2026,1,1), 1)
                self.assertEqual(analyze.call_count, 2)
                self.assertEqual(ex.download.call_count, 1)
            self.assertEqual(len(data['analyses']), 2)
            with patch.object(fi, 'analyze', side_effect=ValueError('invalid output')):
                fi.process(data, ex, ['TEST'], 'failed:7b', td, date(2026,1,1), 1)
            self.assertEqual(next(sheet.rows(data, 'failed:7b', ['TEST']))[4], 'Analysis failed')
            self.assertEqual(next(sheet.rows(data, 'not-run:7b', ['TEST']))[4],
                             'Analysis pending for configured model')
            for model in ('qwen3:4b', 'other:7b'):
                wb = Workbook()
                with patch.object(fi, 'selected', return_value=['TEST']):
                    ws = sheet.build(wb, {'intelligence': {'model': model}}, td)
                self.assertIn(model, ws['A2'].value)
                self.assertTrue(ws['M4'].value.startswith(model + ' |'))
                wb.close()


fi_analyze=fi.analyze
fixture_pdf_bytes=fixture_pdf()

if __name__=='__main__':
    unittest.main()
