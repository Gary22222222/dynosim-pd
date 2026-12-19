import unittest
from component_models import ForwardSurface, LinkService, FifoLink, TransferRequest, WorkerMemory

class Components(unittest.TestCase):
    def test_forward_hull_refuses_unobserved_extreme(self):
        points=[]
        for b,n,c,t in [(1,128,0,1.),(2,128,0,2.),(1,512,0,3.),(1,128,4096,4.),(2,512,4096,5.)]:
            points.append(dict(kind='prefill',batch=b,new_tokens=n,total_context_tokens=c,wall_ms=t))
        surface=ForwardSurface(points,'prefill')
        self.assertEqual(surface.predict_ms(1,128,0),1.)
        with self.assertRaises(ValueError):surface.predict_ms(8,8192,0)
    def test_transfer_queue_and_missing_state_guard(self):
        link=FifoLink(LinkService(.5,100.,'attention'))
        first=link.schedule(TransferRequest('a',0,100_000_000))
        second=link.schedule(TransferRequest('b',0,100_000_000))
        self.assertAlmostEqual(first['done_ms'],1.5)
        self.assertAlmostEqual(second['queue_ms'],1.5)
        self.assertAlmostEqual(second['done_ms'],3.)
        with self.assertRaises(ValueError):link.schedule(TransferRequest('c',3.,0,100))
    def test_memory_event_capacity_and_failure(self):
        mem=WorkerMemory(100,200,100,50,500,10,50)
        self.assertEqual(mem.change(10,1)['active_attention_bytes'],100)
        with self.assertRaises(MemoryError):mem.change(11,0)
        self.assertEqual(mem.active_attention_tokens,10)
        self.assertEqual(mem.snapshot()['allocation_failures'],1)
        mem.change(-10,-1)
        self.assertEqual(mem.snapshot()['active_recurrent_bytes'],0)
if __name__=='__main__':unittest.main()
