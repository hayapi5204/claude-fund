//! Latency benchmark for the pre-trade check: median and p99 in nanoseconds.
//! Usage: cargo run --release --bin latency
use engine::*;
use std::hint::black_box;
use std::time::Instant;

fn main() {
    let n = 1_000_000usize;
    let batch = 100usize;
    let l = Limits { max_order: 30_000.0, max_gross: 1.0, halted: false };
    let b = Book { gross: 50_000.0, equity: 100_000.0 };
    let mut x: u64 = 0x9E3779B97F4A7C15;
    let mut samples = Vec::with_capacity(n / batch);
    for _ in 0..(n / batch) {
        let t = Instant::now();
        for _ in 0..batch {
            x ^= x << 13; x ^= x >> 7; x ^= x << 17;
            let o = Order { qty: (x % 500) as f64 - 250.0, price: 100.0 + (x % 97) as f64 };
            black_box(pre_trade(black_box(&o), black_box(&b), black_box(&l)).is_ok());
        }
        samples.push(t.elapsed().as_nanos() as f64 / batch as f64);
    }
    samples.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let p = |q: f64| samples[((samples.len() as f64 - 1.0) * q) as usize];
    println!("{{\"checks\": {n}, \"median_ns\": {:.2}, \"p99_ns\": {:.2}}}", p(0.5), p(0.99));
}
