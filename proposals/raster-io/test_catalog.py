import unittest
from copy import deepcopy

from catalog import HERE, VOCAB, load, validate


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.ops = load(VOCAB / 'operations.yaml', 'operations')
        self.profiles = load(HERE / 'operations.yaml', 'profiles')
        self.measure = next(p for p in self.profiles if p['id'] == 'measure.instances')

    def test_complete_in_any_order(self):
        counts = validate(self.ops, self.profiles[::-1])
        self.assertEqual(len(counts), len(self.ops))
        self.assertEqual(sum(counts.values()), sum(len(o['signatures']) for o in self.ops))

    def test_missing_signature(self):
        self.profiles.remove(self.measure)
        with self.assertRaisesRegex(ValueError, 'Missing profiles'):
            validate(self.ops, self.profiles)

    def test_duplicate_signature(self):
        self.profiles.append(dict(self.measure, id='other'))
        with self.assertRaisesRegex(ValueError, 'repeated signature'):
            validate(self.ops, self.profiles)

    def test_changed_mask(self):
        for change in [{'optional': False}, {'role': 'role:guide'}, {'accepts': []}]:
            with self.subTest(change=change):
                p = deepcopy(self.measure)
                p['inputs'][2].update(change)
                with self.assertRaisesRegex(ValueError, 'changed'):
                    validate(self.ops, [p])

    def test_missing_output_fields(self):
        self.measure['outputs'][0]['fields'] = []
        with self.assertRaisesRegex(ValueError, 'invalid field list'):
            validate(self.ops, self.profiles)
