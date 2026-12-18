import sys

gtf = sys.argv[1]

with open("annotate.genes.txt") as fh:
    annotate_genes = {
        a[0]: a for a in (x.strip().replace('"', "").split("  ") for x in fh)
    }

with open(gtf) as fh:
    gtf_lines = [x.strip().split("\t") for x in fh]

for line in list(
    filter(
        lambda x: x[2] == "gene",
        filter(
            lambda x: not x[0].startswith("#"),
            gtf_lines,
        ),
    )
):
    newl = []
    newl.append(line[0])
    newl.append(line[3])
    newl.append(line[4])
    newl.append(line[6])
    col9 = line[8].split(" ")
    gene_id_index = col9.index("gene_id")
    gene_id = col9[gene_id_index + 1].strip(";").strip('"')
    newl.append(gene_id)
    try:
        # newl.append(annotate_genes["\""+gene_id+"\""][2].strip("\""))
        newl.append(annotate_genes[gene_id][2].strip('"'))
    except IndexError:
        print(gene_id)
        sys.exit()
    newl.append(annotate_genes[gene_id][1].strip('"'))
    print("\t".join(newl))
