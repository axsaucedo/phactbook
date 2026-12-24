// The same way in as pages.py, with the crate the tool will use. Prints counts and column types, never text.
use rusqlite::{types::ValueRef, Connection, OpenFlags};
use std::collections::BTreeMap;

fn main() -> rusqlite::Result<()> {
    let path = std::env::args().nth(1).expect("a database");
    let con = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    con.busy_timeout(std::time::Duration::from_secs(10))?;
    println!("SQLite {}", rusqlite::version());
    let read = con.unchecked_transaction()?;
    let mut all = read.prepare("select * from notes order by id")?;
    let names: Vec<String> = all.column_names().map(|n| n.to_string()).collect();
    let (mut kinds, mut notes, mut letters) = (BTreeMap::new(), 0, 0);
    let mut rows = all.query([])?;
    while let Some(row) = rows.next()? {
        notes += 1;
        for (i, name) in names.iter().enumerate() {
            let v = row.get_ref(i)?;
            if let (ValueRef::Text(t), "body") = (v, name.as_str()) {
                letters += std::str::from_utf8(t).expect("UTF-8").chars().count();
            }
            *kinds.entry((name.clone(), v.data_type().to_string())).or_insert(0) += 1;
        }
    }
    println!("{notes} notes, {letters} characters in bodies");
    for name in &names {
        let types: Vec<_> = kinds.iter().filter(|((n, _), _)| n == name).map(|((_, t), c)| format!("{t} {c}")).collect();
        if types.len() > 1 {
            println!("{name}: {}", types.join(", "));
        }
    }
    Ok(())
}
