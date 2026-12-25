#!/usr/bin/env bash
# [fetch] phase (the only one with network): download pinned sources, verify
# sha256, build Ruby 4.0.10 and 4.1.0 from source into /work/cache, and build
# the json 3.3.2 C extension for each. Idempotent: a finished build is reused.
set -euo pipefail
C=/work/cache
mkdir -p "$C/dl"

get() {  # url sha256 name
  local out="$C/dl/$3"
  if [ -f "$out" ] && echo "$2  $out" | sha256sum -c --quiet - 2>/dev/null; then echo "cached $3"; return; fi
  curl -fsSL --retry 3 -o "$out.part" "$1"
  echo "$2  $out.part" | sha256sum -c -
  mv "$out.part" "$out"
}

get https://cache.ruby-lang.org/pub/ruby/4.0/ruby-4.0.10.tar.gz \
    b53eef3371fa5d3e3b74340edcd015f06d5d8853968d4e539a5264fce41ed9f1 ruby-4.0.10.tar.gz
get https://cache.ruby-lang.org/pub/ruby/4.1/ruby-4.1.0.tar.gz \
    26d71377347b7d8c608b562684ebdcd052737586da1b0891c4766ec65a6be2d3 ruby-4.1.0.tar.gz
# json 3.3.2 (the version the release notes' Ractor benchmark used), sha256 from rubygems.org
get https://rubygems.org/downloads/json-3.3.2.gem \
    c0bb984ea82012f44b89384d10769b0898030c1068acc5f1cd1b4f2d7ff17759 json-3.3.2.gem
# ruby-bench pinned to commit ad736c2 (2026-12-21)
get https://codeload.github.com/ruby/ruby-bench/tar.gz/ad736c2140ac3baa10b7fab4ed18f760f27a47d9 \
    52d186ee27e19208b289ffc2402edb003f376a05e16eb2539e61ea8001062c24 ruby-bench.tar.gz

build_ruby() {  # version
  local v=$1 prefix="$C/ruby-$1"
  if [ -f "$prefix/.ok" ]; then echo "cached ruby-$v"; return; fi
  rm -rf "$C/src-$v" "$prefix"; mkdir -p "$C/src-$v"
  tar -xzf "$C/dl/ruby-$v.tar.gz" -C "$C/src-$v" --strip-components=1
  ( cd "$C/src-$v"
    ./configure --prefix="$prefix" --disable-install-doc --enable-yjit --enable-zjit > configure.log
    make -j2 > make.log 2>&1 || { tail -40 make.log; exit 1; }
    make install-nodoc > install.log 2>&1 || { tail -40 install.log; exit 1; } )
  "$prefix/bin/ruby" -v
  touch "$prefix/.ok"
}

build_json() {  # version: json 3.3.2 C extension built against that Ruby
  local v=$1 dst="$C/json-$v" ruby="$C/ruby-$1/bin/ruby"
  if [ -f "$dst/.ok" ]; then echo "cached json for $v"; return; fi
  rm -rf "$dst" "$C/jsonsrc-$v"; mkdir -p "$C/jsonsrc-$v"
  tar -xOf "$C/dl/json-3.3.2.gem" data.tar.gz | tar -xz -C "$C/jsonsrc-$v"
  for ext in parser generator; do
    ( cd "$C/jsonsrc-$v/ext/json/ext/$ext" && "$ruby" extconf.rb > /dev/null && make > /dev/null )
  done
  cp -r "$C/jsonsrc-$v/lib" "$dst"
  mkdir -p "$dst/json/ext"
  cp "$C/jsonsrc-$v"/ext/json/ext/parser/parser.so "$C/jsonsrc-$v"/ext/json/ext/generator/generator.so "$dst/json/ext/"
  "$ruby" -I "$dst" -e 'require "json"; raise "wrong json" unless JSON::VERSION == "3.3.2" && JSON::Parser.name == "JSON::Ext::Parser"; puts "json #{JSON::VERSION} #{JSON::Parser} for #{RUBY_VERSION}"'
  touch "$dst/.ok"
}

if [ ! -f "$C/ruby-bench/.ok" ]; then
  rm -rf "$C/ruby-bench"; mkdir -p "$C/ruby-bench"
  tar -xzf "$C/dl/ruby-bench.tar.gz" -C "$C/ruby-bench" --strip-components=1
  touch "$C/ruby-bench/.ok"
fi

for v in 4.0.10 4.1.0; do build_ruby "$v"; build_json "$v"; done
echo "fetch done"
