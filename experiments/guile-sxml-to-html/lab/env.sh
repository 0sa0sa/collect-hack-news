# Debian's guile-3.0, unpacked under /work/cache/guile (see ../fetch.sh), pointed at its own files.
G=/work/cache/guile
M=$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || echo aarch64-linux-gnu)
export PATH=$G/usr/bin:$PATH
export LD_LIBRARY_PATH=$G/usr/lib/$M
export GUILE_SYSTEM_PATH=$G/usr/share/guile/3.0:$G/usr/share/guile/site/3.0:$G/usr/share/guile/site
export GUILE_SYSTEM_COMPILED_PATH=$G/usr/lib/$M/guile/3.0/ccache:$G/usr/lib/$M/guile/3.0/site-ccache
export GUILE_SYSTEM_EXTENSIONS_PATH=$G/usr/lib/$M/guile/3.0/extensions
export GUILE_AUTO_COMPILE=0
export PYTHONPATH=/work/cache/py
