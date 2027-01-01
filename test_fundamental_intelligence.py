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



def completion(result, reason='stop'):
    return {'choices': [{'message': {'content': json.dumps(result)}, 'finish_reason': reason}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 40, 'total_tokens': 140}}


def successful_response(response, packet):
    response.status_code = 200
    response.json.return_value = packet
    return response


class InferenceResilience(unittest.TestCase):
    @patch.dict('os.environ', {'GROQ_API_KEY': 'fixture-secret'})
    @patch('requests.post')
    def test_cloud_requires_successful_completion_and_rejects_truncation(self, post):
        response = successful_response(post.return_value, completion({'insights': [INSIGHT]}, None))
        with self.assertRaisesRegex(ValueError, 'without successful completion'):
            fi.cloud_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})
        response.json.return_value = completion({'insights': [INSIGHT]}, 'length')
        with self.assertRaisesRegex(ValueError, 'token limit'):
            fi.cloud_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})
        response.json.return_value = completion({'insights': [INSIGHT]})
        self.assertEqual(fi.cloud_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})['_usage']['total_tokens'], 140)
        self.assertEqual(response.close.call_count, 3)

    @patch.dict('os.environ', {'GROQ_API_KEY': 'fixture-secret'})
    @patch('time.sleep')
    @patch('requests.post')
    def test_rate_limit_retry_and_quota_stop(self, post, sleep):
        first = Mock(status_code=429, headers={'Retry-After': '2'})
        second = successful_response(Mock(), completion({'insights': [INSIGHT]}))
        post.side_effect = [first, second]
        fi.cloud_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})
        sleep.assert_called_once_with(2)
        post.side_effect = None
        post.return_value = Mock(status_code=429, headers={'Retry-After': '3600'})
        with self.assertRaisesRegex(fi.CloudUnavailable, 'quota'):
            fi.cloud_call('fixture', 'TEST', 'Concall transcript', {1: TEXT})
        self.assertEqual(post.call_count, 3)

    def test_quota_stops_batch_without_erasing_pdf(self):
        with tempfile.TemporaryDirectory() as td:
            data=fi.read_cache(td); ex=Mock()
            for source in (DOC, dict(DOC, symbol='OTHER')):
                data['documents'][fi.document_key(source)]={**source,'status':'Pending download'}
            ex.download.return_value=(fixture_pdf_bytes,DOC['url'])
            with patch.object(fi,'analyze',side_effect=fi.CloudUnavailable('quota')) as a:
                with self.assertRaises(fi.CloudUnavailable):
                    fi.process(data,ex,['TEST','OTHER'],'fixture',td,date(2026,1,1),10)
                self.assertEqual(a.call_count,1)
            self.assertEqual(ex.download.call_count,1)
            cached = fi.read_cache(td)
            self.assertTrue(any(d['status']=='Downloaded; analysis pending' for d in cached['documents'].values()))

    def test_resume_completed_chunks_after_timeout(self):
        # Two distinct pages; force separate chunks by exceeding the character budget.
        pages = {1: TEXT + ' ' + 'x'*900, 2: TEXT + ' ' + 'y'*900}
        settings = fi.inference_settings({'intelligence': {'inference': {'chunk_chars':1000}}})
        doc = dict(DOC, sha256='fixture-content')
        with tempfile.TemporaryDirectory() as td, patch.object(fi, 'pdf_pages', return_value=pages):
            first = Mock(side_effect=[{'insights':[INSIGHT], '_usage': {'total_tokens': 140}}, TimeoutError('read timed out')])
            with self.assertRaisesRegex(RuntimeError, 'chunk 2/.*read timed out'):
                fi.analyze(doc, Path(td)/'test.pdf', 'fixture', first, settings, td)
            self.assertEqual(first.call_count,2)
            self.assertEqual(len(list(Path(td).glob('*.json'))),1)
            # Changing only read timeout must reuse past completed work.
            other_timeout = {**settings,'read_timeout_seconds':120}
            retry = Mock(return_value={'insights':[]})
            result = fi.analyze(doc, Path(td)/'test.pdf', 'fixture', retry, other_timeout, td)
            self.assertEqual(retry.call_count,result['chunk_count']-1)
            self.assertEqual(result['insights'],[INSIGHT])
            self.assertEqual(result['usage']['total_tokens'],140)
            again = Mock(return_value={'insights':[]})
            fi.analyze(doc, Path(td)/'test.pdf', 'fixture', again, other_timeout, td)
            again.assert_not_called()
            # Generation changes must not reuse checkpoint output.
            new_settings = {**other_timeout,'max_completion_tokens':1200}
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
            with patch.object(fi,'cloud_call',return_value={'insights':[INSIGHT]}) as call:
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
        self.assertEqual(fi.inference_settings()['read_timeout_seconds'],90)
        with self.assertRaisesRegex(ValueError,'chunk_chars'):
            fi.inference_settings({'intelligence':{'inference':{'chunk_chars':500}}})
        with self.assertRaisesRegex(ValueError,'max_completion_tokens'):
            fi.inference_settings({'intelligence':{'inference':{'max_completion_tokens':128}}})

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
        self.assertEqual(fi.configured_model({}), 'openai/gpt-oss-120b')
        self.assertEqual(fi.configured_model(config), 'openai/gpt-oss-120b')
        self.assertEqual(fi.configured_model({'intelligence': {'model': 'openai/gpt-oss-20b'}}), 'openai/gpt-oss-20b')
        self.assertEqual(fi.configured_model(config, 'openai/gpt-oss-20b'), 'openai/gpt-oss-20b')
        with self.assertRaises(ValueError):
            fi.configured_model(config, ' ')

    @patch.dict('os.environ', {'GROQ_API_KEY': 'fixture-secret'})
    @patch('requests.post')
    @patch('requests.get')
    def test_check_model_uses_selected_model_and_real_request_format(self, get, post):
        successful_response(get.return_value, {'data': [{'id': 'openai/gpt-oss-20b'}]})
        evidence = dict(INSIGHT, topic='Revenue/profit guidance',
                        quote='We expect revenue growth of 12 percent in FY27.')
        successful_response(post.return_value, completion({'insights': [evidence]}))
        with patch.object(fi, 'read_cache') as cache, patch.object(fi, 'discover') as discover:
            self.assertEqual(fi.main(['--model', 'openai/gpt-oss-20b', '--check-model']), 0)
            cache.assert_not_called()
            discover.assert_not_called()
        self.assertEqual(get.call_args.args[0], fi.GROQ_URL + '/models')
        self.assertEqual(post.call_args.args[0], fi.GROQ_URL + '/chat/completions')
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['model'], 'openai/gpt-oss-20b')
        self.assertEqual(payload['response_format']['json_schema']['schema'], fi.SCHEMA)
        self.assertTrue(payload['response_format']['json_schema']['strict'])
        self.assertFalse(payload['stream'])
        self.assertFalse(post.call_args.kwargs['allow_redirects'])
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer fixture-secret')
        self.assertEqual(post.call_args.kwargs['timeout'], (10, 90))
        self.assertEqual(payload['max_completion_tokens'], 2048)
        self.assertNotIn('fixture-secret', json.dumps(payload))

    @patch.dict('os.environ', {'GROQ_API_KEY': ''})
    @patch('requests.post')
    @patch('requests.get')
    def test_missing_key_never_calls_cloud(self, get, post):
        self.assertEqual(fi.main(['--check-model']), 1)
        get.assert_not_called()
        post.assert_not_called()

    @patch.dict('os.environ', {'GROQ_API_KEY': 'fixture-secret'})
    @patch('requests.post')
    @patch('requests.get')
    def test_check_model_rejects_missing_or_invalid_outputs(self, get, post):
        successful_response(get.return_value, {'data': []})
        self.assertEqual(fi.main(['--check-model']), 1)
        post.assert_not_called()
        successful_response(get.return_value, {'data': [{'id': fi.DEFAULT_MODEL}]})
        successful_response(post.return_value, completion({'insights': []}))
        self.assertEqual(fi.main(['--check-model']), 1)

    @patch.dict('os.environ', {'GROQ_API_KEY': 'fixture-secret'})
    @patch('requests.post')
    def test_cloud_document_to_workbook_usage_and_legacy_cache(self, post):
        successful_response(post.return_value, completion({'insights': [INSIGHT]}))
        with tempfile.TemporaryDirectory() as td:
            data = fi.read_cache(td)
            ex = Mock()
            ex.download.return_value = (fixture_pdf_bytes, DOC['url'])
            data['documents'][fi.document_key(DOC)] = {**DOC, 'status': 'Pending download'}
            fi.process(data, ex, ['TEST'], fi.DEFAULT_MODEL, td, date(2026,1,1), 1, fetch_only=True)
            doc = next(iter(data['documents'].values()))
            # Historical provider output must not be interpreted as a new cloud result.
            old_key = f"1|{fi.DEFAULT_MODEL}|TEST|{doc['sha256']}"
            data['analyses'][old_key] = {'insights': [INSIGHT]}
            self.assertEqual(next(sheet.rows(data, fi.DEFAULT_MODEL, ['TEST']))[4],
                             'Analysis pending for configured model')
            fi.process(data, ex, ['TEST'], fi.DEFAULT_MODEL, td, date(2026,1,1), 1)
            self.assertEqual(post.call_count,1)
            self.assertEqual(ex.download.call_count,1)
            result = data['analyses'][fi.analysis_key(doc, fi.DEFAULT_MODEL)]
            self.assertEqual(result['provider'], 'Groq')
            self.assertEqual(result['usage']['total_tokens'], 140)
            self.assertIn(old_key, data['analyses'])
            wb = Workbook()
            with patch.object(fi, 'selected', return_value=['TEST']):
                ws = sheet.build(wb, {}, td)
            payload = sheet_payload(ws)
            self.assertIn('140 tokens', ws['M4'].value)
            self.assertTrue(any('Groq' in str(row['values'][12]) for row in payload['data']))
            wb.close()

    def test_model_switch_reuses_pdf_but_separates_insights_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            data = fi.read_cache(td)
            data['documents'][fi.document_key(DOC)] = {**DOC, 'status': 'Pending download'}
            ex = Mock()
            ex.download.return_value = (fixture_pdf_bytes, DOC['url'])
            with patch.object(fi, 'analyze', side_effect=lambda d,p,m,**kw: fi_analyze(
                    d,p,m,lambda *args: {'insights':[INSIGHT]},**kw)) as analyze:
                for model in ('openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'openai/gpt-oss-120b'):
                    fi.process(data, ex, ['TEST'], model, td, date(2026,1,1), 1)
                self.assertEqual(analyze.call_count, 2)
                self.assertEqual(ex.download.call_count, 1)
            self.assertEqual(len(data['analyses']), 2)
            with patch.object(fi, 'analyze', side_effect=ValueError('invalid output')):
                fi.process(data, ex, ['TEST'], 'failed:7b', td, date(2026,1,1), 1)
            self.assertEqual(next(sheet.rows(data, 'failed:7b', ['TEST']))[4], 'Analysis failed')
            self.assertEqual(next(sheet.rows(data, 'not-run:7b', ['TEST']))[4],
                             'Analysis pending for configured model')
            for model in ('openai/gpt-oss-120b', 'openai/gpt-oss-20b'):
                wb = Workbook()
                with patch.object(fi, 'selected', return_value=['TEST']):
                    ws = sheet.build(wb, {'intelligence': {'model': model}}, td)
                self.assertIn(model, ws['A2'].value)
                self.assertTrue(ws['M4'].value.startswith(model + ' | Groq'))
                wb.close()


fi_analyze=fi.analyze
fixture_pdf_bytes=fixture_pdf()

if __name__=='__main__':
    unittest.main()
