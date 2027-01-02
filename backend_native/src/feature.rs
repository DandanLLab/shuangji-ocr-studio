//! 20×20 / 400 维字形特征提取（从 Python model_file_engine.py 逐行移植，保持算法一致）。
use image::RgbImage;

pub const DEFAULT_FEATURE_N: usize = 20;

/// 返回 L2 归一化后的 n*n 维特征；空白图返回 None。
pub fn extract_feature_from_rgb(img: &RgbImage, n: usize) -> Option<Vec<f32>> {
    let w = img.width() as usize;
    let h = img.height() as usize;
    let total = w * h;
    if total == 0 {
        return None;
    }
    let raw = img.as_raw();
    let mut g = vec![0f32; total];
    let mut dark = 0usize;
    let mut bright = 0usize;
    for i in 0..total {
        let r = raw[i * 3] as f32;
        let gg = raw[i * 3 + 1] as f32;
        let b = raw[i * 3 + 2] as f32;
        let v = 0.299 * r + 0.587 * gg + 0.114 * b;
        if v < 96.0 {
            dark += 1;
        }
        if v > 180.0 {
            bright += 1;
        }
        g[i] = v;
    }
    if (dark as f64 / total as f64) > 0.45 && (bright as f64 / total as f64) > 0.006 {
        for v in g.iter_mut() {
            *v = 255.0 - *v;
        }
    }
    let step = (w.min(h) / 24).max(1);
    let mut samp: Vec<f32> = Vec::new();
    let mut y = 0usize;
    while y < h {
        let mut x = 0usize;
        while x < w {
            samp.push(g[y * w + x]);
            x += step;
        }
        y += step;
    }
    if samp.is_empty() {
        return None;
    }
    samp.sort_by(|a, b| a.total_cmp(b));
    let bg = if samp.len() % 2 == 1 {
        samp[samp.len() / 2]
    } else {
        (samp[samp.len() / 2 - 1] + samp[samp.len() / 2]) * 0.5
    };

    let mut x0 = usize::MAX;
    let mut x1 = 0usize;
    let mut y0 = usize::MAX;
    let mut y1 = 0usize;
    let mut found = false;
    for yy in 0..h {
        for xx in 0..w {
            if (g[yy * w + xx] - bg).abs() > 20.0 {
                if xx < x0 {
                    x0 = xx;
                }
                if xx > x1 {
                    x1 = xx;
                }
                if yy < y0 {
                    y0 = yy;
                }
                if yy > y1 {
                    y1 = yy;
                }
                found = true;
            }
        }
    }
    if !found || x0 > x1 || y0 > y1 {
        return None;
    }
    let bw = x1 - x0 + 1;
    let bh = y1 - y0 + 1;
    let mut v = vec![0f32; bw * bh];
    for yy in y0..=y1 {
        for xx in x0..=x1 {
            let val = g[yy * w + xx];
            if (val - bg).abs() > 20.0 {
                v[(yy - y0) * bw + (xx - x0)] = (val - bg).abs();
            }
        }
    }
    let inner = n.saturating_sub(4).max(1);
    let sc = (inner as f64 / bw as f64).min(inner as f64 / bh as f64);
    let nw = ((bw as f64 * sc).round_ties_even() as usize).max(1).min(inner);
    let nh = ((bh as f64 * sc).round_ties_even() as usize).max(1).min(inner);

    // numpy.linspace(0, bh-1, nh) / linspace(0, bw-1, nw)
    let lin = |count: usize, end: usize| -> Vec<f64> {
        if count <= 1 {
            vec![0.0]
        } else {
            (0..count)
                .map(|i| i as f64 * end as f64 / (count - 1) as f64)
                .collect()
        }
    };
    let yi = lin(nh, bh - 1);
    let xi = lin(nw, bw - 1);
    let mut small = vec![0f32; nw * nh];
    for iy in 0..nh {
        let fy = yi[iy];
        let y0i = fy.floor() as usize;
        let y1i = (y0i + 1).min(bh - 1);
        let wy = (fy - y0i as f64) as f32;
        for ix in 0..nw {
            let fx = xi[ix];
            let x0i = fx.floor() as usize;
            let x1i = (x0i + 1).min(bw - 1);
            let wx = (fx - x0i as f64) as f32;
            let top = v[y0i * bw + x0i] * (1.0 - wx) + v[y0i * bw + x1i] * wx;
            let bot = v[y1i * bw + x0i] * (1.0 - wx) + v[y1i * bw + x1i] * wx;
            small[iy * nw + ix] = top * (1.0 - wy) + bot * wy;
        }
    }
    let mut grid = vec![0f32; n * n];
    let ox = (n - nw) / 2;
    let oy = (n - nh) / 2;
    for iy in 0..nh {
        for ix in 0..nw {
            grid[(oy + iy) * n + (ox + ix)] = small[iy * nw + ix];
        }
    }
    let tot: f64 = grid.iter().map(|&x| x as f64).sum();
    if tot > 0.0 {
        let mut sx = 0f64;
        let mut sy = 0f64;
        for yy in 0..n {
            for xx in 0..n {
                let val = grid[yy * n + xx] as f64;
                sx += val * xx as f64;
                sy += val * yy as f64;
            }
        }
        let cx = sx / tot;
        let cy = sy / tot;
        let center = (n - 1) as f64 * 0.5;
        let dx = (center - cx).round_ties_even() as i32;
        let dy = (center - cy).round_ties_even() as i32;
        if dx != 0 || dy != 0 {
            let mut g2 = vec![0f32; n * n];
            let ys0 = (-dy).max(0) as usize;
            let ys0_end = (n as i32 - dy).min(n as i32).max(0) as usize;
            let xs0 = (-dx).max(0) as usize;
            let xs0_end = (n as i32 - dx).min(n as i32).max(0) as usize;
            for yy in ys0..ys0_end {
                for xx in xs0..xs0_end {
                    let ty = (yy as i32 + dy) as usize;
                    let tx = (xx as i32 + dx) as usize;
                    if ty < n && tx < n {
                        g2[ty * n + tx] = grid[yy * n + xx];
                    }
                }
            }
            grid = g2;
        }
    }
    let norm: f64 = grid.iter().map(|&x| (x as f64) * (x as f64)).sum::<f64>().sqrt();
    let denom = if norm > 0.0 { norm } else { 1.0 };
    Some(grid.into_iter().map(|x| (x as f64 / denom) as f32).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blank_image_has_no_feature() {
        let img = RgbImage::from_pixel(32, 32, image::Rgb([255, 255, 255]));
        assert!(extract_feature_from_rgb(&img, 20).is_none());
    }

    #[test]
    fn stroke_image_is_normalized() {
        let mut img = RgbImage::from_pixel(32, 32, image::Rgb([250, 250, 250]));
        for y in 6..26 {
            for x in 14..18 {
                img.put_pixel(x, y, image::Rgb([10, 10, 10]));
            }
        }
        let f = extract_feature_from_rgb(&img, 20).expect("feature");
        assert_eq!(f.len(), 400);
        let norm: f32 = f.iter().map(|x| x * x).sum::<f32>().sqrt();
        assert!((norm - 1.0).abs() < 1e-4, "norm={norm}");
    }
}
