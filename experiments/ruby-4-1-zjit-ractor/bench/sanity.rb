# What this Ruby is: version, JITs compiled in, json in use, and two 4.1 changes.
require "json"
puts RUBY_DESCRIPTION
puts "yjit_built=#{defined?(RubyVM::YJIT) ? true : false} zjit_built=#{defined?(RubyVM::ZJIT) ? true : false}"
puts "json=#{JSON::VERSION} parser=#{JSON::Parser.name}"
puts "Symbol#to_s frozen?=#{:foo.to_s.frozen?}"
r = Ractor.new { 1 + 1 }
puts "Ractor value=#{r.value}"
raise "SANITY FAIL: expected json 3.3.2 C ext" unless JSON::VERSION == "3.3.2" && JSON::Parser.name == "JSON::Ext::Parser"
raise "SANITY FAIL: JITs missing" unless defined?(RubyVM::YJIT) && defined?(RubyVM::ZJIT)
puts "sanity ok"
