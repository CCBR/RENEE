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


genelist = []
chrs = []
with open("karyobed.bed", "w") as f, open(sys.argv[1]) as gtf:
    for i in gtf:
        if i.startswith("#"):
            continue
        j = i.strip().split("\t")
        if j[2] == "gene":
            start = j[3]
            end = j[4]
            gene_name = get_gene_name(j[-1])
            if gene_name not in genelist:
                genelist.append(gene_name)
                outtxt = []
                outtxt.append(j[0])
                outtxt.append(start)
                outtxt.append(end)
                outtxt.append(j[6])
                outtxt.append(gene_name)
                f.write("\t".join(outtxt) + "\n")
                chrs.append(j[0])
chrs = list(set(chrs))
for c in chrs:
    with open("karyobed." + c + ".bed", "w") as f, open("karyobed.bed") as bed:
        for i in bed:
            j = i.strip().split("\t")
            if j[0] == c:
                f.write(i)
