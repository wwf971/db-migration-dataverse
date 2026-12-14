//! Python's `random.Random`, number for number: the Mersenne Twister seeded as python seeds it from an int, and the
//! ways python draws from it (getrandbits, random, randrange, randint, choice, sample, uniform). What is made of
//! seeded rows (the examples of the app) is the same whichever backend makes it.
//!
//! ```text
//! PyRandom::new(seed)     random.Random(seed) of a non-negative int
//! uuid4_of(bits)          str(uuid.UUID(int=bits, version=4))
//! ```

const N: usize = 624;
const M: usize = 397;

pub struct PyRandom {
    mt: [u32; N],
    index: usize,
}

impl PyRandom {
    /// random.Random(seed): the seed's 32-bit words, the lowest first, given to init_by_array
    pub fn new(seed: u128) -> PyRandom {
        let mut key: Vec<u32> = Vec::new();
        let mut rest = seed;
        while rest > 0 {
            key.push(rest as u32);
            rest >>= 32;
        }
        if key.is_empty() {
            key.push(0);
        }
        let mut out = PyRandom { mt: [0; N], index: N };
        out.init_by_array(&key);
        out
    }

    fn init_genrand(&mut self, seed: u32) {
        self.mt[0] = seed;
        for i in 1..N {
            self.mt[i] = 1_812_433_253u32.wrapping_mul(self.mt[i - 1] ^ (self.mt[i - 1] >> 30)).wrapping_add(i as u32);
        }
        self.index = N;
    }

    fn init_by_array(&mut self, key: &[u32]) {
        self.init_genrand(19_650_218);
        let (mut i, mut j) = (1usize, 0usize);
        for _ in 0..N.max(key.len()) {
            self.mt[i] = (self.mt[i] ^ (self.mt[i - 1] ^ (self.mt[i - 1] >> 30)).wrapping_mul(1_664_525)).wrapping_add(key[j]).wrapping_add(j as u32);
            i += 1;
            j += 1;
            if i >= N {
                self.mt[0] = self.mt[N - 1];
                i = 1;
            }
            if j >= key.len() {
                j = 0;
            }
        }
        for _ in 0..N - 1 {
            self.mt[i] = (self.mt[i] ^ (self.mt[i - 1] ^ (self.mt[i - 1] >> 30)).wrapping_mul(1_566_083_941)).wrapping_sub(i as u32);
            i += 1;
            if i >= N {
                self.mt[0] = self.mt[N - 1];
                i = 1;
            }
        }
        self.mt[0] = 0x8000_0000;
    }

    fn next_u32(&mut self) -> u32 {
        if self.index >= N {
            for k in 0..N {
                let y = (self.mt[k] & 0x8000_0000) | (self.mt[(k + 1) % N] & 0x7fff_ffff);
                let mut next = self.mt[(k + M) % N] ^ (y >> 1);
                if y & 1 != 0 {
                    next ^= 0x9908_b0df;
                }
                self.mt[k] = next;
            }
            self.index = 0;
        }
        let mut y = self.mt[self.index];
        self.index += 1;
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c_5680;
        y ^= (y << 15) & 0xefc6_0000;
        y ^ (y >> 18)
    }

    /// getrandbits(k), 0 < k <= 128: 32-bit words, the lowest first, the last cut to what is left
    pub fn getrandbits(&mut self, bit_count: u32) -> u128 {
        if bit_count <= 32 {
            return u128::from(self.next_u32() >> (32 - bit_count.max(1)));
        }
        let mut out: u128 = 0;
        let mut left = bit_count as i64;
        let mut shift = 0;
        while left > 0 {
            let mut word = self.next_u32();
            if left < 32 {
                word >>= 32 - left;
            }
            out |= u128::from(word) << shift;
            shift += 32;
            left -= 32;
        }
        out
    }

    /// random(): a float in [0, 1) of 53 bits
    pub fn random(&mut self) -> f64 {
        let a = f64::from(self.next_u32() >> 5);
        let b = f64::from(self.next_u32() >> 6);
        (a * 67_108_864.0 + b) * (1.0 / 9_007_199_254_740_992.0)
    }

    /// _randbelow(n), n > 0: getrandbits of n's length until one is below n
    pub fn randbelow(&mut self, n: u128) -> u128 {
        let bit_count = 128 - n.leading_zeros();
        loop {
            let found = self.getrandbits(bit_count);
            if found < n {
                return found;
            }
        }
    }

    /// randrange(start, stop), start < stop
    pub fn randrange(&mut self, start: i64, stop: i64) -> i64 {
        start + self.randbelow((stop - start) as u128) as i64
    }

    /// randint(a, b): both ends taken
    pub fn randint(&mut self, low: i64, high: i64) -> i64 {
        self.randrange(low, high + 1)
    }

    /// choice(seq)
    pub fn choice<'a, T>(&mut self, list: &'a [T]) -> &'a T {
        &list[self.randbelow(list.len() as u128) as usize]
    }

    /// the indices sample(population, k) takes of a population of n, in its order of taking them
    pub fn sample_index(&mut self, n: usize, k: usize) -> Vec<usize> {
        let mut set_size = 21usize;
        if k > 5 {
            // 4 ** ceil(log(k * 3, 4))
            let exponent = ((k as f64 * 3.0).ln() / 4f64.ln()).ceil() as u32;
            set_size += 4usize.pow(exponent);
        }
        let mut out = Vec::with_capacity(k);
        if n <= set_size {
            let mut pool: Vec<usize> = (0..n).collect();
            for i in 0..k {
                let j = self.randbelow((n - i) as u128) as usize;
                out.push(pool[j]);
                pool[j] = pool[n - i - 1];
            }
        } else {
            let mut selected = std::collections::HashSet::new();
            for _ in 0..k {
                let mut j = self.randbelow(n as u128) as usize;
                while selected.contains(&j) {
                    j = self.randbelow(n as u128) as usize;
                }
                selected.insert(j);
                out.push(j);
            }
        }
        out
    }

    /// sample(population, k)
    pub fn sample<T: Clone>(&mut self, list: &[T], k: usize) -> Vec<T> {
        self.sample_index(list.len(), k).into_iter().map(|index| list[index].clone()).collect()
    }

    /// uniform(a, b)
    pub fn uniform(&mut self, low: f64, high: f64) -> f64 {
        low + (high - low) * self.random()
    }
}

/// str(uuid.UUID(int=bits, version=4)): the variant and the version set, written 8-4-4-4-12
pub fn uuid4_of(bits: u128) -> String {
    let mut value = bits;
    value &= !(0xc000u128 << 48);
    value |= 0x8000u128 << 48;
    value &= !(0xf000u128 << 64);
    value |= 4u128 << 76;
    let hex = format!("{value:032x}");
    format!("{}-{}-{}-{}-{}", &hex[0..8], &hex[8..12], &hex[12..16], &hex[16..20], &hex[20..32])
}

/// python's round(x, digits) of a float: to the nearest, a tie to the even, on the exact value
pub fn py_round(value: f64, digits: usize) -> f64 {
    format!("{value:.digits$}").parse().unwrap_or(value)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_numbers_python_draws() {
        let mut random = PyRandom::new(7);
        assert_eq!((random.getrandbits(128), random.getrandbits(32), random.getrandbits(5)), (134351473349708985578604307872871789624, 2795742288, 1));
        assert_eq!((random.random(), random.random()), (0.07243628666754276, 0.5358820043066892));
        let ten: Vec<i64> = (0..10).collect();
        let hundred: Vec<i64> = (0..100).collect();
        assert_eq!((random.randrange(0, 200), random.randint(1, 5), *random.choice(&ten)), (93, 5, 0));
        assert_eq!(random.sample(&ten, 3), vec![8, 3, 0]);
        assert_eq!(random.sample(&hundred, 7), vec![11, 55, 53, 8, 30, 70, 54]);
        assert_eq!(random.uniform(18.0, 120.0), 24.029271620056896);
        assert_eq!(py_round(random.uniform(18.0, 120.0), 2), 75.68);
        assert_eq!(uuid4_of(random.getrandbits(128)), "a09f76b5-a170-4338-b926-3059f28c105d");
        let mut other = PyRandom::new(123456789012345);
        assert_eq!((other.getrandbits(32), other.randrange(0, 1_000_000_000_000)), (2896848117, 318774571736));
        assert_eq!(PyRandom::new(0).getrandbits(32), 3626764237);
        assert_eq!([py_round(0.125, 2), py_round(2.675, 2), py_round(0.375, 2), py_round(1.25, 1), py_round(0.05, 1)], [0.12, 2.67, 0.38, 1.2, 0.1]);
    }
}
