# The release notes' Ractor benchmark, rebuilt from its description: the main
# Ractor (or parent process) generates 20000 x N JSON documents and hands them
# to N workers, which parse them. Ractors get each string with send(move: true);
# forked children get it through a pipe. Prints one JSON line.
#   ruby ractor_json.rb ractor|fork N inline|pre [docs_per_worker]
# inline: the main side generates each document right before handing it over
#         (the timed region includes generation, as the release notes describe it).
# pre:    all documents are generated before the clock starts (hand-off + parsing only).
require "json"

mode, n, gen, per = ARGV[0], Integer(ARGV[1]), ARGV[2], Integer(ARGV[3] || 20_000)
abort "mode must be ractor or fork" unless %w[ractor fork].include?(mode)
abort "gen must be inline or pre" unless %w[inline pre].include?(gen)
total = per * n

def doc(i)
  JSON.generate({ "id" => i, "name" => "user-#{i}", "active" => i.even?, "score" => (i * 37 % 1000) / 10.0,
                  "tags" => ["t#{i % 7}", "t#{i % 11}", "t#{i % 13}"],
                  "address" => { "city" => "city-#{i % 50}", "zip" => format("%05d", i % 100_000) },
                  "history" => Array.new(20) { |k| { "k" => k, "v" => (i + k) % 97 } } })
end

def work(doc)  # what each worker does with one document
  h = JSON.parse(doc)
  h["id"] + h["history"].sum { |e| e["v"] }
end

pre = gen == "pre" ? Array.new(total) { |i| doc(i) } : nil
each_doc = ->(&blk) { total.times { |i| blk.call(pre ? pre[i] : doc(i), i) } }
t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
results =
  if mode == "ractor"
    workers = Array.new(n) do
      Ractor.new do
        count = sum = 0
        while (s = Ractor.receive) != :done
          sum += work(s)
          count += 1
        end
        [count, sum]
      end
    end
    each_doc.call { |d, i| workers[i % n].send(d, move: true) }
    workers.each { |w| w.send(:done) }
    workers.map(&:value)
  else
    kids = []
    n.times do
      r, w = IO.pipe
      rr, rw = IO.pipe
      pid = fork do
        w.close; rr.close
        kids.each { |_, ow, orr| ow.close; orr.close }  # earlier siblings' pipe ends, or they never see EOF
        count = sum = 0
        r.each_line { |line| sum += work(line); count += 1 }
        rw.puts "#{count} #{sum}"
        exit!(0)
      end
      r.close; rw.close
      kids << [pid, w, rr]
    end
    each_doc.call { |d, i| kids[i % n][1].puts(d) }
    kids.map do |pid, w, rr|
      w.close
      res = rr.read.split.map(&:to_i)
      Process.wait(pid)
      res
    end
  end
secs = Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0

# Sanity: every document parsed exactly once, and the checksum matches.
want_sum = (0...total).sum { |i| i + (0...20).sum { |k| (i + k) % 97 } }
count, sum = results.transpose.map(&:sum)
unless count == total && sum == want_sum && results.size == n
  abort "SANITY FAIL: parsed #{count}/#{total} docs, checksum #{sum} != #{want_sum}"
end
puts JSON.generate({ "mode" => mode, "n" => n, "gen" => gen, "docs" => total, "secs" => secs.round(4), "ruby" => RUBY_VERSION,
                     "json" => JSON::VERSION, "parser" => JSON::Parser.name })
