mod replay;
use fieldroom_core::DraftStore;
use std::{env, io, sync::mpsc::channel, time::Duration};
fn main() {
    let args: Vec<_> = env::args().collect();
    let store = DraftStore::open(&args[1]);
    let timeout = Duration::from_secs(5);
    let (tx, rx) = channel();
    match args[3].as_str() {
        "step" => println!("{}", replay::next_step(args[2].parse().unwrap())),
        "save" => {
            store.save(
                &args[2],
                serde_json::from_reader(io::stdin()).unwrap(),
                move |r| tx.send(r.map(Some)).unwrap(),
            );
            rx.recv_timeout(timeout).unwrap().unwrap();
        }
        "read" => {
            let _subscription = store.observe(&args[2], move |v| tx.send(v).unwrap());
            println!(
                "{}",
                rx.recv_timeout(timeout).unwrap().unwrap().unwrap().answers
            );
        }
        _ => panic!("expected save or read"),
    }
    store.close();
}
