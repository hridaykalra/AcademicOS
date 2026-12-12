from collections import defaultdict
from random import Random
import unittest

from academicos.engines.planner import Work, allocate, subtract


class PlannerProperties(unittest.TestCase):
    def test_eligibility_and_demand_over_one_thousand_scenarios(self):
        for seed in range(1000):
            random = Random(seed)
            shared = (random.randrange(40, 80), random.randrange(85, 120))
            windows = subtract([(0, 100), (120, 235)], [shared])
            pinned = ((1, "learn", 1, 120, 135),)
            windows = subtract(windows, [(120, 135)])
            work = [Work(i,i%3,f"Topic {i}","learn",random.randrange(0, 13)*5,i,
                         random.choice((None, 61, 143, 221)), eligible=random.randrange(0,30),
                         excluded=((145,170),) if i%2 else ())
                    for i in range(1, random.randrange(3, 10))]
            preview = allocate(windows, work, 25, lambda minute: minute//120, pinned)
            self.assertEqual(preview, allocate(windows, work, 25, lambda minute: minute//120,
                                               pinned), seed)
            allocations, remaining = preview
            planned = defaultdict(int)
            last_end = 0
            for block in allocations:
                self.assertGreaterEqual(block.start, last_end, seed)
                self.assertEqual((block.start % 5, block.end % 5), (0,0), seed)
                self.assertGreaterEqual(block.start, block.work.eligible, seed)
                self.assertLessEqual(block.end, block.work.cutoff or 235, seed)
                self.assertTrue(any(a <= block.start < block.end <= b for a,b in windows), seed)
                self.assertFalse(any(block.start < b and block.end > a
                                     for a,b in block.work.excluded), seed)
                planned[block.work.topic] += min(block.end-block.start, block.work.demand)
                last_end = block.end
            deficit = {row.topic: row.demand for row in remaining}
            for row in work:
                credited_pin = min(15,row.demand) if row.topic == 1 else 0
                self.assertEqual(planned[row.topic] + deficit.get(row.topic, 0) + credited_pin,
                                 row.demand, seed)
