#[path = "../../app.rs"]
mod app;
use app::{App, Ask, LEFT};
use ::crossterm;
use crossterm::{cursor, event, execute, queue, style::{Attribute, Print, SetAttribute}, terminal::{self, *}};
use std::io::{BufWriter, Result, Write, stdout};
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

// Cut or fill to exactly this many cells. A wide character that would be cut in half is left out.
fn cells(s: &str, width: usize) -> String {
    let (mut out, mut used) = (String::new(), 0);
    for g in s.graphemes(true) {
        if used + g.width() > width { break }
        out.push_str(g);
        used += g.width();
    }
    out + &" ".repeat(width - used)
}

fn draw(a: &mut App, first: &mut usize) -> Result<()> {
    let (w, h) = terminal::size()?;
    let (w, h) = (w as usize, h.saturating_sub(1) as usize);
    let left = (LEFT as usize).min(w);
    a.fit(w.saturating_sub(left + 1), h);
    *first = (*first).clamp((a.sel + 1).saturating_sub(h.max(1)), a.sel);
    let mut o = BufWriter::new(stdout());
    queue!(o, BeginSynchronizedUpdate)?;
    for y in 0..h {
        let n = *first + y;
        let title = cells(a.titles.get(n).map_or("", |t| t), left);
        let mark = match (n == a.sel, a.in_page) { (false, _) => Attribute::Reset, (_, true) => Attribute::Bold, _ => Attribute::Reverse };
        queue!(o, cursor::MoveTo(0, y as u16), SetAttribute(mark), Print(title), SetAttribute(Attribute::Reset))?;
        if w <= left { continue }
        queue!(o, cursor::MoveTo(left as u16, y as u16), Print("│"), Clear(ClearType::UntilNewLine))?;
        if let Some(r) = a.rows.get(a.top + y) {
            let [x, link, z] = a.parts(r);
            queue!(o, Print(x), SetAttribute(Attribute::Reverse), Print(link), SetAttribute(Attribute::Reset), Print(z))?;
        }
    }
    queue!(o, cursor::MoveTo(0, h as u16), SetAttribute(Attribute::Bold), Print(cells(&a.status(), w)), SetAttribute(Attribute::Reset))?;
    queue!(o, EndSynchronizedUpdate)?;
    o.flush()
}

fn enter() -> Result<()> {
    enable_raw_mode()?;
    execute!(stdout(), EnterAlternateScreen, cursor::Hide)
}

fn leave() {
    let _ = disable_raw_mode();
    let _ = execute!(stdout(), LeaveAlternateScreen, cursor::Show);
}

fn main() -> Result<()> {
    let mut a = App::new(std::env::args_os().nth(1).expect("a folder").into());
    let mut first = 0;
    let hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| { leave(); hook(info) }));
    enter()?;
    loop {
        draw(&mut a, &mut first)?;
        match a.handle(event::read()?) {
            Ask::Quit => break,
            Ask::Edit(path, line) => {
                leave();
                let done = app::edit(&path, line);
                enter()?;
                a.reload();
                if let Err(e) = done { a.msg = format!("editor: {e}") }
            }
            Ask::Nothing => {}
        }
    }
    leave();
    Ok(())
}
