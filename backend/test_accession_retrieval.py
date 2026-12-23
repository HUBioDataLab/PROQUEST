import unittest
from unittest.mock import patch
import pandas as pd
from src import promptForRag as rag
from src.proteinRetriverFromFTS import primary_accessions


class AccessionTests(unittest.TestCase):
    def test_lookup(self):
        hits = primary_accessions("p69905, P69905 and P68871. XP69905Z", 10)
        self.assertEqual(list(hits), ["P69905", "P68871"])
        self.assertIn("HBA_HUMAN", hits["P69905"])
        self.assertFalse(primary_accessions("XP69905Z", 1))

    def test_fusion(self):
        other = pd.DataFrame({"Protein ID": ["P68871", "P69905"], "Content": ["other", "duplicate"]})
        with patch.object(rag, "retrieveRelatedProteins", return_value=other), \
             patch.object(rag, "retrieveRelatedProteinsFromBM25", return_value=other), \
             patch.object(rag, "retrieveRelatedProteinsFTS", return_value=other):
            for k in (1, 2, 10):
                rows = rag.hybridRetrieveRelatedProteins("Name UniProt P69905.", k)
                self.assertEqual(rows["Protein ID"].tolist(), ["P69905", "P68871"][:k])
                self.assertIn("HBA_HUMAN", rows.iloc[0]["Content"])
            self.assertEqual(rag.hybridRetrieveRelatedProteins("hemoglobin", 2).iloc[0]["Protein ID"], "P68871")
