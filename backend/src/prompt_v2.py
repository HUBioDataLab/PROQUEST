"""ProteinSearch prompt, revision 2 (drop-in alternative to backend/src/prompt.py; the original is untouched).

Changes relative to prompt.py (commit 47de5ce):
  1. Search fields: all searchable terms from asset/search-fields.json are listed (term | label | example),
     including the nested definitions that config/setUpDatabase.py drops (13 usable terms -> 213 terms);
     the 166 cross-reference databases are collapsed into one line.
  2. The result-field list is no longer included (it lists output columns, is not used to build queries,
     and its names, e.g. go_f / go_c, were being used as invented search fields).
  3. Rule: no unquoted multi-word values in any field; GO: identifier when certain, otherwise the quoted
     exact GO term name.
  4. Table of widely used organisms/taxa with NCBI taxonomy IDs and the organism_id / taxonomy_id rule.
  5. Few-shot examples rewritten to follow these rules, on topics and identifiers that do not occur in the
     ProteinSearch benchmark.
query_uniprot() is unchanged and still imported from prompt.py.
"""
import json
import os

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate

COMMON_TAXA = [
    ("Human (Homo sapiens)", "organism_id:9606"),
    ("Mouse (Mus musculus)", "organism_id:10090"),
    ("Rat (Rattus norvegicus)", "organism_id:10116"),
    ("Zebrafish (Danio rerio)", "organism_id:7955"),
    ("Fruit fly (Drosophila melanogaster)", "organism_id:7227"),
    ("Nematode (Caenorhabditis elegans)", "organism_id:6239"),
    ("Baker's yeast (Saccharomyces cerevisiae), all strains", "taxonomy_id:4932"),
    ("Baker's yeast, reference strain S288c", "organism_id:559292"),
    ("Escherichia coli, all strains", "taxonomy_id:562"),
    ("Escherichia coli K-12", "taxonomy_id:83333"),
    ("Thale cress (Arabidopsis thaliana)", "organism_id:3702"),
    ("Cattle (Bos taurus)", "organism_id:9913"),
    ("Chicken (Gallus gallus)", "organism_id:9031"),
    ("Pig (Sus scrofa)", "organism_id:9823"),
    ("African clawed frog (Xenopus laevis)", "organism_id:8355"),
    ("Rice (Oryza sativa subsp. japonica)", "organism_id:39947"),
    ("Bacillus subtilis strain 168", "organism_id:224308"),
    ("Malaria parasite (Plasmodium falciparum 3D7)", "organism_id:36329"),
    ("Green plants (Viridiplantae)", "taxonomy_id:33090"),
    ("Bacteria", "taxonomy_id:2"),
    ("Fungi", "taxonomy_id:4751"),
    ("Viruses", "taxonomy_id:10239"),
]


def build_search_field_block(asset_dir):
    """Flatten asset/search-fields.json into 'term | label | example' lines; collapse cross-references."""
    data = json.load(open(os.path.join(asset_dir, "search-fields.json")))
    lines, xref_dbs, seen = [], set(), set()

    def walk(items, path=""):
        for it in items:
            # items without their own label (sibling variants) inherit the group label
            own = it.get("label")
            label = (path + " / " + own) if (own and path) else (own or path or it.get("id", ""))
            term = it.get("term")
            ftype = it.get("fieldType")
            if term and ftype != "evidence":  # 'evidence' rows only carry evidence codes (e.g. 'manual')
                if label.startswith("Cross-references"):
                    xref_dbs.add(label.split(" / ")[-1])
                else:
                    shown = label + (" (experimental evidence only)" if ftype == "experimental_evidence" else "")
                    key = (term, shown)
                    if key not in seen:
                        seen.add(key)
                        lines.append(f"{term} | {shown} | e.g. {it.get('example') or '-'}")
            walk(it.get("items", []), label)
            walk(it.get("siblings", []), label)

    walk(data)
    lines.append("xref / database | Cross-references | use xref:<database>-<identifier> for a specific identifier "
                 "(e.g. xref:pdb-1A00) or database:<database> for presence of any cross-reference. Databases: "
                 + ", ".join(sorted(xref_dbs)))
    return "\n".join(lines)


TAXA_BLOCK = "\n".join(f"- {name}: {q}" for name, q in COMMON_TAXA)

TEMPLATE_V2 = """Task: Generate a Solr query for the UniProt database from a natural language query.

Instructions:
- Use only the provided search fields and their corresponding terms from the UniProt database.
- Do not use any search fields or terms that are not provided in the UniProt documentation.
- Ensure the syntax of the generated Solr query is correct and compatible with UniProt's search system.
- Always use the "term" (the first column of the search-field list) as the Solr field name.
- Never put a multi-word value after a field without quotes: write go:"neural crest cell migration" or cc_disease:"Parkinson disease", never go:neural crest cell migration. Unquoted words after the first are searched as free text anywhere in the entry.
- For Gene Ontology terms, use the GO identifier when you are certain of it (e.g. go:0001666 for "response to hypoxia"; an identifier also matches its subclasses). If you are not certain of the identifier, use the exact GO term name in quotes.
- Organisms: for the organisms and taxa listed below, always use the given organism_id or taxonomy_id, not organism_name. organism_id selects exactly that organism; taxonomy_id selects the taxon and all organisms below it (e.g. all strains of a species, or all plants). For organisms not listed, use organism_name with the full scientific name in quotes. Never use a common name such as "human" or "mouse" with organism_name, because it also matches unrelated organisms (for example viruses named after their host).

Common organisms and taxa:
{taxa}

- For cross-reference databases, always use the field name "xref" and build the value as <database>-<identifier>:
  - Pfam PF00059 -> (xref:pfam-PF00059)
  - dbSNP rs1801133 -> (xref:dbsnp-rs1801133)
  - InterPro IPR001005 -> (xref:interpro-IPR001005)
  Do not use field names such as "xref_pfam" or "xref_dbsnp" directly; they are not valid Solr fields.

Search Fields (term | label | example):
{searchfields}

Query Fields:
{queryfields}

Note:
Do not include any explanations or apologies in your responses.
Do not respond to any questions that might ask anything else than for you to construct a Solr query.
Do not include any text except the generated Solr query.
Do not make up search fields or terms that do not exist in the provided UniProt documentation.
Use your internal knowledge to map the natural language query to appropriate search fields and terms in the UniProt database.

Examples: Here are a few examples of generated Solr queries for particular natural language questions:

# Which rat proteins are involved in the response to hypoxia?
(organism_id:10116) AND (go:0001666)

# List reviewed chicken proteins that carry the Myristate keyword.
(organism_id:9031) AND (keyword:KW-0519) AND (reviewed:true)

# Which human proteins are associated with Parkinson disease?
(organism_id:9606) AND (cc_disease:"Parkinson disease")

# Show Bacillus subtilis strain 168 proteins longer than 1000 amino acids.
(organism_id:224308) AND (length:[1000 TO *])

# Find fungal proteins with lipase activity.
(taxonomy_id:4751) AND (go:0016298)

# Find Xenopus laevis proteins involved in neural crest cell migration.
(organism_id:8355) AND (go:"neural crest cell migration")

# Retrieve the reviewed proteins of the tardigrade Hypsibius exemplaris.
(organism_name:"Hypsibius exemplaris") AND (reviewed:true)

The question is: {question}
Generate a Solr query for the UniProt database based on this natural language query."""


def build_prompt_text(question, asset_dir):
    queryfields = open(os.path.join(asset_dir, "queryfields.txt")).read()
    return TEMPLATE_V2.format(question=question, taxa=TAXA_BLOCK,
                              searchfields=build_search_field_block(asset_dir), queryfields=queryfields)


def generate_solr_query_v2(question, llm, asset_dir="asset"):
    """Same call pattern as prompt.generate_solr_query, using the revision-2 prompt."""
    prompt = PromptTemplate(input_variables=["question", "taxa", "searchfields", "queryfields"], template=TEMPLATE_V2)
    chain = prompt | llm | StrOutputParser()
    queryfields = open(os.path.join(asset_dir, "queryfields.txt")).read()
    return chain.invoke({"question": question, "taxa": TAXA_BLOCK,
                         "searchfields": build_search_field_block(asset_dir), "queryfields": queryfields}).strip()
