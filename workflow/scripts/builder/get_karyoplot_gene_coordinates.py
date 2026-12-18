import sys


def get_gene_name(j):
    searchfor = "gene_name"
    if searchfor not in j:
        searchfor = "gene_id"
    k = j.split()
    ind = -1
    for i, field in enumerate(k):
        if field == searchfor:
            ind = i + 1
            break
    m = k[ind].split('"')[1]
    return m


print("chr", "coord", "gene_name", "strand", sep="\t")
genelist = []
with open(sys.argv[1]) as gtf:
    for i in gtf:
        if i.startswith("#"):
            continue
        j = i.strip().split("\t")
        if j[2] == "gene":
            coord = int((int(j[3]) + int(j[4])) * 0.5)
            gene_name = get_gene_name(j[-1])
            if gene_name not in genelist:
                genelist.append(gene_name)
                print(j[0], coord, gene_name, j[6], sep="\t")
