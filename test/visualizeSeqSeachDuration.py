import pandas as pd
import matplotlib.pyplot as plt

file_path = "/home/g1-bbm-project/melike2/PROQUEST/test/seqsearch.xlsx"

df = pd.read_excel(file_path)

embedding_col = "Embedding Duration (in seconds)"
search_col = "Search Duration (in seconds)"

df[embedding_col] = (
    df[embedding_col]
    .astype(str)
    .str.replace(",", ".", regex=False)
    .astype(float)
)

df[search_col] = (
    df[search_col]
    .astype(str)
    .str.replace(",", ".", regex=False)
    .astype(float)
)

df[embedding_col] = (
    df[embedding_col]
    - df[embedding_col].astype(int)
)

df["Total Sequence Search Duration (in seconds)"] = (
    df[embedding_col] + df[search_col]
)

df = df.sort_values(by="Length")

plt.figure(figsize=(14, 7))

plt.scatter(
    df["Length"],
    df[embedding_col],
    alpha=0.6,
    s=20,
    label="Sequence Embedding Duration"
)

plt.scatter(
    df["Length"],
    df[search_col],
    alpha=0.6,
    s=20,
    label="Sequence Search Duration"
)

plt.scatter(
    df["Length"],
    df["Total Sequence Search Duration (in seconds)"],
    alpha=0.6,
    s=20,
    label="Total Sequence Search Duration"
)

plt.xlabel("Protein Sequence Length")
plt.ylabel("Duration (seconds)")
plt.title("Effect of Protein Sequence Length on Processing Time")

plt.xscale("log")

plt.legend()
plt.grid(True)

plt.tight_layout()

output_path = "protein_sequence_duration_analysis.png"

plt.savefig(output_path, dpi=300)

print(f"Saved plot as: {output_path}")

plt.show()