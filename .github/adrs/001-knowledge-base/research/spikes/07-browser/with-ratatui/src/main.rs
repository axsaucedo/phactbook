#[path = "../../app.rs"]
mod app;
use app::{App, Ask, LEFT};
use ratatui::{crossterm, prelude::*, widgets::{Block, Borders, List, ListState, Paragraph}};
use crossterm::{event, execute, terminal::{BeginSynchronizedUpdate, EndSynchronizedUpdate}};
use std::io::{Result, stdout};

fn draw(f: &mut Frame, a: &mut App, list: &mut ListState) {
    let [main, status] = Layout::vertical([Constraint::Fill(1), Constraint::Length(1)]).areas(f.area());
    let [left, right] = Layout::horizontal([Constraint::Length(LEFT), Constraint::Fill(1)]).areas(main);
    let block = Block::new().borders(Borders::LEFT);
    let page = block.inner(right);
    a.fit(page.width as usize, page.height as usize);
    list.select(Some(a.sel));
    let mark = if a.in_page { Modifier::BOLD } else { Modifier::REVERSED };
    f.render_stateful_widget(List::new(a.titles.iter().map(|t| t.as_str())).highlight_style(mark), left, list);
    let rows: Vec<Line> = a.rows.iter().skip(a.top).take(a.height).map(|r| {
        let [x, y, z] = a.parts(r);
        Line::from(vec![x.into(), y.reversed(), z.into()])
    }).collect();
    f.render_widget(Paragraph::new(rows).block(block), right);
    f.render_widget(a.status().bold(), status);
}

fn main() -> Result<()> {
    let mut a = App::new(std::env::args_os().nth(1).expect("a folder").into());
    let mut list = ListState::default();
    let mut term = ratatui::init();
    loop {
        // The pair of codes marks one whole frame, for the terminal and for a test.
        execute!(stdout(), BeginSynchronizedUpdate)?;
        term.draw(|f| draw(f, &mut a, &mut list))?;
        execute!(stdout(), EndSynchronizedUpdate)?;
        match a.handle(event::read()?) {
            Ask::Quit => break,
            Ask::Edit(path, line) => {
                ratatui::restore();
                let done = app::edit(&path, line);
                term = ratatui::init();
                a.reload();
                if let Err(e) = done { a.msg = format!("editor: {e}") }
            }
            Ask::Nothing => {}
        }
    }
    ratatui::restore();
    Ok(())
}
