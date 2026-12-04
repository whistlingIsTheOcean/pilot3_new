import json
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pilot_search.evidence import ContentDocument, MethodSection, validate_citations
from pilot_search.evidence.paper_tools import PaperTools, chunks, resolve_arxiv, pdf_document
from pilot_search.models import Paper
from pilot_search.query.experiments import ModelUnavailable


class PaperToolTests(unittest.TestCase):
    def test_invalid_tool_id_and_pdf_keep_fallback_available(self):
        paper = Paper('arxiv:1706.03762', 'Attention Is All You Need')
        doc = ContentDocument('https://arxiv.org/html/1706.03762', 'Training uses Adam optimization.')
        with TemporaryDirectory() as folder:
            tools = PaperTools(folder, encoder=lambda _: (_ for _ in ()).throw(ModelUnavailable('test')))
            with patch('pilot_search.evidence.paper_tools._fetch', return_value=(doc,)):
                bundle = tools.retrieve((paper,), 'optimization', lambda *_: {
                    'calls': [{'tool': 'list_paper_sections', 'paper_id': []}],
                })
            self.assertTrue(bundle.snippets)
        with TemporaryDirectory() as folder:
            tools = PaperTools(folder)
            with patch('pilot_search.evidence.paper_tools._fetch', return_value=()), \
                 patch('pilot_search.evidence.paper_tools._read', return_value=b'%PDF-1.7\nMalformed'):
                bundle = tools.retrieve((paper,), 'optimization')
            self.assertFalse(bundle.snippets)
            self.assertEqual(bundle.unavailable[0].paper_id, paper.id)
    def test_direct_identifiers_and_wrong_title_rejected(self):
        self.assertEqual(resolve_arxiv(Paper('x', 'Title', url='https://arxiv.org/pdf/1706.03762v7.pdf')), '1706.03762v7')
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>https://arxiv.org/abs/1706.03762v7</id><title>Wrong title</title><author><name>A Author</name></author></entry></feed>'
        with patch('pilot_search.evidence.paper_tools._read', return_value=atom):
            with self.assertRaises(ValueError):resolve_arxiv(Paper('x', 'Other title', authors=('A Author',)))

    def test_title_and_author_alignment(self):
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>https://arxiv.org/abs/1706.03762v7</id><title>Attention Is All You Need</title><author><name>Ashish Vaswani</name></author></entry></feed>'
        with patch('pilot_search.evidence.paper_tools._read', return_value=atom):
            self.assertEqual(resolve_arxiv(Paper('x', 'Attention Is All You Need', authors=('Ashish Vaswani',))), '1706.03762v7')
            with self.assertRaises(ValueError):resolve_arxiv(Paper('x', 'Attention Is All You Need', authors=('Other Author',)))

    def test_chunk_offsets_and_cache(self):
        doc=ContentDocument('https://arxiv.org/html/1706.03762', 'Introduction\n\n'+ 'Background. '*100+'\n\nTraining\n\nThe model uses Adam optimization.', sections=(MethodSection('Training',1229,1300),))
        self.assertTrue(all(0 <= a < b <= len(doc.text) and b-a <= 900 for a,b in chunks(doc)))
        with TemporaryDirectory() as folder:
            tool=PaperTools(folder,encoder=lambda _: (_ for _ in ()).throw(ModelUnavailable('test')))
            paper=Paper('arxiv:1706.03762','Attention Is All You Need')
            with patch('pilot_search.evidence.paper_tools._fetch',return_value=(doc,)):
                results=tool.search(paper,'Adam optimization',1)
            self.assertIn('Adam',results[0].text)
            self.assertEqual(doc.text[results[0].start:results[0].end],results[0].text)
            from pilot_search.evidence import EvidenceBundle
            validate_citations(EvidenceBundle((paper.id,),results),[r.evidence_id for r in results])
            second=PaperTools(folder)
            with patch('pilot_search.evidence.paper_tools.resolve_arxiv',side_effect=AssertionError('network')):
                self.assertEqual(second.document(paper).text,doc.text)

    def test_pdf_fallback_and_bounded_tools(self):
        doc=ContentDocument('https://arxiv.org/pdf/1706.03762','Training uses Adam.\n\nAttention combines queries and keys.')
        with TemporaryDirectory() as folder:
            tool=PaperTools(folder,encoder=lambda _: (_ for _ in ()).throw(ModelUnavailable('test')))
            paper=Paper('arxiv:1706.03762','Attention Is All You Need')
            decisions=[]
            def complete(system,payload):
                decisions.append(payload)
                return {'calls':[{'tool':'search_paper_passages','paper_id':paper.id,'query':'Adam'},
                                 {'tool':'search_paper_passages','paper_id':'other','query':'secret'}]}
            with patch('pilot_search.evidence.paper_tools._fetch',return_value=()),patch('pilot_search.evidence.paper_tools.pdf_document',return_value=doc) as pdf:
                bundle=tool.retrieve((paper,),'训练优化器是什么',complete)
            pdf.assert_called_once()
            self.assertEqual(len(decisions),3)
            self.assertTrue(bundle.snippets)
            self.assertTrue(all(t['paper_id']==paper.id for t in tool.trace))

    def test_pdf_text_extraction(self):
        class Page:
            def extract_text(self):return 'Training uses Adam optimization. '*12
        class Reader:
            def __init__(self,_):self.pages=[Page()]
        with patch('pilot_search.evidence.paper_tools._read',return_value=b'%PDF'),patch('pypdf.PdfReader',Reader):
            doc=pdf_document('1706.03762')
        self.assertEqual(doc.sections[0].title,'PDF 第 1 页')

    def test_workflow_prefers_body_and_exposes_trace(self):
        from types import SimpleNamespace
        from pilot_search.workflow import ResearchService
        from pilot_search.evidence import EvidenceBundle, EvidenceSnippet, _evidence_id
        text='The optimizer is Adam.'
        url='https://arxiv.org/html/1706.03762'
        snippet=EvidenceSnippet(_evidence_id('p',url,'full_text',0,len(text),text),
            'p',url,'full_text',0,len(text),text,'Optimizer')
        paper=Paper('p','Title',url=url,abstract='Abstract cannot answer optimizer question.')
        tools=type('Tools',(),{'trace':[{'tool':'search_paper_passages'}],
            'retrieve':lambda self,*args:EvidenceBundle(('p',),(snippet,))})()
        run=SimpleNamespace(pool=SimpleNamespace(papers=(paper,)),acemap_results=(paper,),multi_hop_results=())
        result=ResearchService(paper_tools=tools).answer(run,'optimizer',('p',))
        self.assertEqual(result.citations,(snippet,))
        self.assertEqual(result.tool_trace[0]['tool'],'search_paper_passages')

    def test_corrupt_cache_is_not_used(self):
        from pathlib import Path
        import hashlib
        with TemporaryDirectory() as directory:
            paper=Paper('arxiv:1706.03762','Title')
            path=Path(directory)/(hashlib.sha256(paper.id.encode()).hexdigest()+'.json')
            path.write_text(json.dumps({'title':'Title','authors':[],
                'document':{'text':'tampered'},'text_sha256':'wrong'}))
            with self.assertRaises(ValueError):PaperTools(directory).document(paper)
