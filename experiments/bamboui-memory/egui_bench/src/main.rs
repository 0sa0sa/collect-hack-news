//! egui/eframe port of BamboUI's examples/random_bench scene.
//! BENCH_ANIM=0 draws once and stays idle; BENCH_ANIM=1 (default) ticks at 60 Hz.
//! Prints FIRST_RENDER_US once, on entering the first ui() call.

use eframe::egui::{self, Color32, CornerRadius, FontId, Margin, RichText, Stroke, Vec2};
use std::time::{Duration, Instant};

const CARDS: usize = 25;
const BARS: u64 = 32;
const PALETTE: [u32; 8] = [0x60A5FA, 0xF472B6, 0x34D399, 0xFBBF24, 0xA78BFA, 0xFB7185, 0x22D3EE, 0xFB923C];

fn rgb(c: u32) -> Color32 {
    Color32::from_rgb((c >> 16) as u8, (c >> 8) as u8, c as u8)
}

#[derive(Clone, Copy, Default)]
struct Card { value: u32, progress: u32, accent: u32, code: u32 }

fn next_rand(s: &mut u32) -> u32 {
    *s ^= *s << 13;
    *s ^= *s >> 17;
    *s ^= *s << 5;
    *s
}

struct Bench { start: Instant, printed: bool, animate: bool, frame: u64, cards: [Card; CARDS] }

impl Bench {
    fn new(start: Instant) -> Self {
        let mut seed = 0x5EED1234u32;
        let mut cards = [Card::default(); CARDS];
        for c in cards.iter_mut() {
            c.value = next_rand(&mut seed) % 1000;
            c.progress = next_rand(&mut seed) % 101;
            c.accent = next_rand(&mut seed) % 8;
            c.code = next_rand(&mut seed) % 9000 + 1000;
        }
        let animate = std::env::var("BENCH_ANIM").map(|v| v != "0").unwrap_or(true);
        Bench { start, printed: false, animate, frame: 0, cards }
    }
}

fn label(ui: &mut egui::Ui, text: &str, size: f32, color: u32) {
    ui.label(RichText::new(text).font(FontId::proportional(size)).color(rgb(color)));
}

impl eframe::App for Bench {
    fn ui(&mut self, root: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let ctx = root.ctx().clone();
        if !self.printed {
            self.printed = true;
            println!("FIRST_RENDER_US {}", self.start.elapsed().as_micros());
        }
        let frame_no = self.frame;
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(rgb(0x0B1018)).inner_margin(Margin::same(24)))
            .show(root, |ui| {
                ui.spacing_mut().item_spacing = Vec2::new(12.0, 12.0);
                ui.horizontal(|ui| {
                    ui.vertical(|ui| {
                        ui.spacing_mut().item_spacing.y = 2.0;
                        ui.label(RichText::new("Random UI Benchmark").font(FontId::proportional(24.0)).strong().color(rgb(0xF1F5F9)));
                        label(ui, "seed 0x5EED1234 · 25 cards · 32 bars", 11.0, 0x7C8CA0);
                    });
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        egui::Frame::new().fill(rgb(0x121B26)).stroke(Stroke::new(1.0, rgb(0x243446)))
                            .corner_radius(CornerRadius::same(9)).inner_margin(Margin::symmetric(12, 7))
                            .show(ui, |ui| label(ui, &format!("FRAME {:04}", frame_no), 12.0, 0x9FB3C8));
                    });
                });
                let avail = ui.available_width();
                let card_w = (avail - 4.0 * 12.0) / 5.0;
                ui.spacing_mut().item_spacing.y = 12.0;
                for row in 0..5 {
                    ui.horizontal(|ui| {
                        for col in 0..5 {
                            let i = row * 5 + col;
                            let c = self.cards[i];
                            let accent = rgb(PALETTE[(c.accent % 8) as usize]);
                            egui::Frame::new().fill(rgb(0x111A24)).stroke(Stroke::new(1.0, rgb(0x1E2C3B)))
                                .corner_radius(CornerRadius::same(12)).inner_margin(Margin::same(12))
                                .show(ui, |ui| ui.vertical(|ui| {
                                    ui.set_width(card_w - 26.0);
                                    ui.set_height(100.0 - 26.0);
                                    ui.spacing_mut().item_spacing.y = 4.0;
                                    ui.horizontal(|ui| {
                                        label(ui, &format!("Item {:02}", i + 1), 11.0, 0x8FA3B8);
                                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                            let (r, p) = ui.allocate_painter(Vec2::splat(8.0), egui::Sense::hover());
                                            p.circle_filled(r.rect.center(), 4.0, accent);
                                        });
                                    });
                                    ui.label(RichText::new(format!("{:03}", c.value)).font(FontId::proportional(24.0)).strong().color(rgb(0xE8F1FA)));
                                    ui.horizontal(|ui| {
                                        let w = ui.available_width() - 40.0;
                                        let (r, p) = ui.allocate_painter(Vec2::new(w, 5.0), egui::Sense::hover());
                                        p.rect_filled(r.rect, CornerRadius::same(3), rgb(0x1C2836));
                                        let mut fill = r.rect;
                                        fill.set_width(w * c.progress as f32 / 100.0);
                                        p.rect_filled(fill, CornerRadius::same(3), accent);
                                        label(ui, &format!("{:03}%", c.progress), 10.0, 0x8FA3B8);
                                    });
                                }));
                        }
                    });
                }
                egui::Frame::new().fill(rgb(0x111A24)).stroke(Stroke::new(1.0, rgb(0x1E2C3B)))
                    .corner_radius(CornerRadius::same(14)).inner_margin(Margin::same(14))
                    .show(ui, |ui| {
                        ui.set_height(78.0 - 28.0);
                        ui.horizontal(|ui| {
                            ui.vertical(|ui| {
                                ui.set_width(118.0);
                                ui.spacing_mut().item_spacing.y = 2.0;
                                label(ui, "LIVE SIGNAL", 9.5, 0x8FA3B8);
                                label(ui, &format!("frame {:04}", frame_no), 11.0, 0xD7E3EF);
                            });
                            let w = ui.available_width();
                            let (r, p) = ui.allocate_painter(Vec2::new(w, 46.0), egui::Sense::hover());
                            let gap = 3.0;
                            let bw = (w - gap * (BARS as f32 - 1.0)) / BARS as f32;
                            for i in 0..BARS {
                                let h = 8.0 + ((i * 17 + frame_no * 7) % 37) as f32;
                                let x = r.rect.left() + i as f32 * (bw + gap);
                                let rect = egui::Rect::from_min_max(egui::pos2(x, r.rect.bottom() - h), egui::pos2(x + bw, r.rect.bottom()));
                                p.rect_filled(rect, CornerRadius::same(3), rgb(PALETTE[(i % 8) as usize]));
                            }
                        });
                    });
            });
        if self.animate {
            self.frame += 1;
            ctx.request_repaint_after(Duration::from_secs_f64(1.0 / 60.0));
        }
    }
}

fn main() -> eframe::Result {
    let start = Instant::now();
    let mut options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default().with_inner_size([1080.0, 760.0]).with_title("egui Random Benchmark"),
        renderer: eframe::Renderer::Wgpu,
        ..Default::default()
    };
    // Vulkan only, as in the upstream comparison (no GL fallback).
    if let eframe::egui_wgpu::WgpuSetup::CreateNew(ref mut create) = options.wgpu_options.wgpu_setup {
        create.instance_descriptor.backends = eframe::wgpu::Backends::VULKAN;
    }
    eframe::run_native("egui Random Benchmark", options, Box::new(move |_cc| Ok(Box::new(Bench::new(start)))))
}
