# Compile the variants of src/catalog.c. Same compiler, same flags; only the
# two switches change.   bash build.sh before | after
set -eu
mkdir -p bin
cc() { gcc -O2 -Wall -Wextra -DPARSE=$1 -DDEDUP=$2 -o "bin/$3" src/catalog.c; }
case "$1" in
  before)
    cc 0 0 catalog-before ;;            # sscanf on the whole rest + linear duplicate check
  after)
    cc 1 1 catalog-after                # both fixed
    cc 1 0 catalog-parsefix             # only the sscanf input fixed
    cc 0 1 catalog-dedupfix             # only the duplicate check fixed
    cc 1 2 catalog-control ;;           # parsefix, duplicate check walked newest-first
esac
ls -l bin/ | awk 'NR>1 {print $5, $9}'
