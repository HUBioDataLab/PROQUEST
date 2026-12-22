import pandas as pd
import matplotlib.pyplot as plt

sequence_search_file = "/home/g1-bbm-project/melike2/PROQUEST/test/seqsearch.xlsx"
blast_results_file = "/home/g1-bbm-project/melike2/PROQUEST/test/blast_search_results.txt"

seq_df = pd.read_excel(sequence_search_file)

embedding_col = "Embedding Duration (in seconds)"
search_col = "Search Duration (in seconds)"
total_col = "Total Sequence Search Duration (in seconds)"

for col in [embedding_col, search_col]:
    seq_df[col] = (
        seq_df[col]
        .astype(str)
        .str.replace(",", ".", regex=False)
        .astype(float)
    )

seq_df[embedding_col] = seq_df[embedding_col] - seq_df[embedding_col].astype(int)

seq_df[total_col] = seq_df[embedding_col] + seq_df[search_col]

blast_df = pd.read_csv(blast_results_file, sep="\t")

blast_duration_col = "Search Duration (in seconds)"

blast_df[blast_duration_col] = (
    blast_df[blast_duration_col]
    .astype(str)
    .str.replace(",", ".", regex=False)
    .astype(float)
)

seq_df = seq_df.sort_values(by="Length")
blast_df = blast_df.sort_values(by="Length")

plt.figure(figsize=(14, 7))

plt.scatter(
    seq_df["Length"],
    seq_df[total_col],
    color="green",
    alpha=0.6,
    s=20,
    label="Sequence Search (Total)"
)

plt.scatter(
    blast_df["Length"],
    blast_df[blast_duration_col],
    color="red",
    alpha=0.6,
    s=20,
    label="BLAST Search"
)

plt.xlabel("Protein Sequence Length")
plt.ylabel("Duration (seconds)")
plt.title("Sequence Search vs BLAST Runtime Comparison")

plt.xscale("log")
plt.legend()
plt.grid(True)

plt.tight_layout()

output_path = "sequence_vs_blast_scatter.png"
plt.savefig(output_path, dpi=300)

print(f"Saved plot as: {output_path}")

plt.show()