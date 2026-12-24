// The look, tried on the same browser: exact neon colours, a selection that moves, and no wake-up at rest.
#[path = "../../../app.rs"]
mod app;
use app::{App, Ask, LEFT};
use ratatui::{crossterm, prelude::*, widgets::{List, ListState, Paragraph}};
use crossterm::{event, execute, terminal::{BeginSynchronizedUpdate, EndSynchronizedUpdate}};
use std::{io::{Result, stdout}, time::{Duration, Instant}};

type Rgb = (u8, u8, u8);
const NEON: Rgb = (184, 44, 255);
const NEON_DEEP: Rgb = (55, 13, 77);
const TURN: [Rgb; 3] = [(168, 112, 255), (0, 176, 255), (255, 94, 135)];
const SELECT: Rgb = (50, 34, 77);
const GROUND: Rgb = (16, 8, 28);
const QUIET: Rgb = (84, 64, 120);
const TEXT: Rgb = (222, 212, 240);
const MOVE: f32 = 0.2;

fn rgb(c: Rgb) -> Color { Color::Rgb(c.0, c.1, c.2) }

fn mix(a: Rgb, b: Rgb, t: f32) -> Rgb {
    let m = |a: u8, b: u8| (a as f32 + (b as f32 - a as f32) * t).round() as u8;
    (m(a.0, b.0), m(a.1, b.1), m(a.2, b.2))
}

struct Look { ph: bool, from: f32, since: Option<Instant> }

impl Look {
    // In ph the shader turns the colour. Elsewhere it turns here, once in 56 cells.
    fn glow(&self, x: u16, y: u16) -> Rgb {
        if self.ph { return NEON }
        let at = (x + y) as f32 % 56.0 / 56.0 * 3.0;
        mix(TURN[at as usize], TURN[(at as usize + 1) % 3], at.fract())
    }

    fn neon(&self, f: &mut Frame, area: Rect) {
        for p in area.positions() {
            let c = rgb(self.glow(p.x, p.y));
            f.buffer_mut()[p].set_fg(c);
        }
    }

    // Where the selection is drawn now. The selection itself has moved already.
    fn at(&self, to: usize) -> f32 {
        let t = self.since.map_or(1.0, |s| (s.elapsed().as_secs_f32() / MOVE).min(1.0));
        let to = to as f32;
        self.from + (to - self.from) * (1.0 - (1.0 - t).powi(4))
    }
}

fn draw(f: &mut Frame, a: &mut App, list: &mut ListState, look: &Look) {
    let ground = if look.ph { Color::Reset } else { rgb(GROUND) };
    let all = f.area();
    f.buffer_mut().set_style(all, Style::new().fg(rgb(TEXT)).bg(ground));
    let [main, status] = Layout::vertical([Constraint::Fill(1), Constraint::Length(1)]).areas(f.area());
    let [left, line, page] = Layout::horizontal([Constraint::Length(LEFT), Constraint::Length(1), Constraint::Fill(1)]).areas(main);
    let [head, names] = Layout::vertical([Constraint::Length(1), Constraint::Fill(1)]).areas(left);
    f.render_widget(Line::from(" knowledge base").bold().bg(rgb(if look.ph { NEON_DEEP } else { mix(GROUND, look.glow(0, 0), 0.25) })), head);
    look.neon(f, head);
    list.select(Some(a.sel));
    f.render_stateful_widget(List::new(a.titles.iter().map(|t| t.as_str())), names, list);
    let at = look.at(a.sel) - list.offset() as f32;
    for y in 0..names.height {
        // Between two rows both have a part of the ground, so that it slides and does not jump.
        let part = 1.0 - (y as f32 - at).abs();
        if part > 0.0 {
            let row = Rect { y: names.y + y, height: 1, ..names };
            f.buffer_mut().set_style(row, Style::new().bg(rgb(mix(if look.ph { (0, 0, 0) } else { GROUND }, SELECT, part))));
        }
    }
    f.render_widget(Paragraph::new(vec![Line::from("│"); line.height as usize]).fg(rgb(QUIET)), line);
    if a.in_page { look.neon(f, line) }
    a.fit(page.width as usize, page.height as usize);
    for (y, r) in a.rows.iter().skip(a.top).take(a.height).enumerate() {
        let row = Rect { y: page.y + y as u16, height: 1, ..page };
        let [x, link, z] = a.parts(r);
        f.render_widget(Line::from(vec![x.into(), link.bg(rgb(SELECT)), z.into()]), row);
        if a.lines[r.line].starts_with("# ") { look.neon(f, row) }
    }
    f.render_widget(format!("{} of {}  {}", a.sel + 1, a.titles.len(), a.status()).fg(rgb(QUIET)), status);
}

fn main() -> Result<()> {
    let mut a = App::new(std::env::args_os().nth(1).expect("a folder").into());
    let mut list = ListState::default();
    let mut look = Look { ph: std::env::var_os("PH_PANE").is_some(), from: 0.0, since: None };
    let mut term = ratatui::init();
    loop {
        if look.since.is_some_and(|s| s.elapsed().as_secs_f32() >= MOVE) { look.since = None; look.from = a.sel as f32 }
        execute!(stdout(), BeginSynchronizedUpdate)?;
        term.draw(|f| draw(f, &mut a, &mut list, &look))?;
        execute!(stdout(), EndSynchronizedUpdate)?;
        // A clock only while something moves. A key ends the wait at once, and at rest nothing wakes us.
        if look.since.is_some() && !event::poll(Duration::from_millis(16))? { continue }
        let (sel, seen) = (a.sel, look.at(a.sel));
        if let Ask::Quit = a.handle(event::read()?) { break }
        if a.sel != sel { look.from = seen; look.since = Some(Instant::now()) }
    }
    ratatui::restore();
    Ok(())
}
