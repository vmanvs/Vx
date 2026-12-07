//===- facts.rs - Vx Compiler --------------------------------------*- Rust -*-===//
//
// Part of the Vx Project, under the Apache License v2.0 with LLVM Exceptions.
// See LICENSE for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// The facts that the prover knows at one point of a function, with a map from each name to the
// facts that name it. An assignment then visits only the facts about its variable.
//
//===----------------------------------------------------------------------===//

use crate::hir::check::raw::{any_name, expr_mentions, no_fact};
use crate::symbol::Symbol;
use crate::syntax::Expr;
use std::collections::HashMap;

/// A new fact goes into the map after about this many looks at it. To add a fact costs more than to
/// look at it, and each branch of an `if` starts with a new list that may see only one assignment.
const LOOKS_BEFORE_MAP: usize = 8;

/// A list of facts. Code outside this file can read the list as a slice, but can change it only
/// through these methods, because a fact that the map misses would stay after it stops being true.
///
/// The map can hold too much, but never too little: it has an entry for each name of each fact
/// before `indexed`. It can also hold an entry for a fact that is gone, so a reader checks the
/// fact itself.
#[derive(Debug, Default)]
pub struct Facts {
    list: Vec<Expr>,
    by_name: HashMap<Symbol, Vec<usize>>,
    /// The facts for which `expr_mentions` answers true for every name.
    about_any_name: Vec<usize>,
    /// How many facts are in the map. They are the first ones of the list.
    indexed: usize,
    /// How many times a rewrite looked at a fact that was not in the map, since the map last grew.
    looks: usize,
}

impl Facts {
    pub fn push(&mut self, fact: Expr) {
        self.list.push(fact);
    }

    pub fn extend(&mut self, facts: impl IntoIterator<Item = Expr>) {
        self.list.extend(facts);
    }

    pub fn pop(&mut self) -> Option<Expr> {
        let last = self.list.pop();
        self.indexed = self.indexed.min(self.list.len());
        last
    }

    pub fn truncate(&mut self, len: usize) {
        self.list.truncate(len);
        self.indexed = self.indexed.min(self.list.len());
    }

    /// Removes the facts from `at` on, and returns them.
    pub fn split_off(&mut self, at: usize) -> Vec<Expr> {
        let removed = self.list.split_off(at);
        self.indexed = self.indexed.min(at);
        removed
    }

    pub fn into_vec(self) -> Vec<Expr> {
        self.list
    }

    /// Puts `0 == 0` in place of each fact for which `ends` is true. It looks at every fact.
    pub fn end_each(&mut self, ends: impl Fn(&Expr) -> bool) {
        for fact in self.list.iter_mut().filter(|fact| ends(fact)) {
            *fact = no_fact();
        }
    }

    /// Puts `rewrite(fact)` in place of each fact that names `name`. It looks at the facts that
    /// the map has for `name`, and at each fact that is not in the map yet.
    pub fn rewrite_each_naming(&mut self, name: &str, rewrite: impl Fn(&Expr) -> Expr) {
        if self.looks >= LOOKS_BEFORE_MAP * (self.list.len() - self.indexed) {
            self.add_new_facts_to_map();
        }
        self.looks += self.list.len() - self.indexed;
        for fact in &mut self.list[self.indexed..] {
            if expr_mentions(fact, name) {
                *fact = rewrite(fact);
            }
        }

        let mut slots = self.by_name.remove(name).unwrap_or_default();
        slots.append(&mut self.about_any_name);
        slots.retain(|slot| *slot < self.indexed);
        slots.sort_unstable();
        slots.dedup();
        debug_assert!(
            self.list[..self.indexed]
                .iter()
                .enumerate()
                .all(
                    |(slot, fact)| !expr_mentions(fact, name) || slots.binary_search(&slot).is_ok()
                ),
            "the map must have each fact that names `{name}`"
        );
        for slot in slots {
            let fact = &mut self.list[slot];
            if !expr_mentions(fact, name) {
                continue;
            }
            let new = rewrite(fact);
            let changed = new != *fact;
            *fact = new;
            // The map still has the other names of a fact that did not change.
            self.add_to_map(slot, (!changed).then_some(name));
        }
    }

    fn add_new_facts_to_map(&mut self) {
        for slot in self.indexed..self.list.len() {
            self.add_to_map(slot, None);
        }
        self.indexed = self.list.len();
        self.looks = 0;
    }

    /// Adds the names of the fact at `slot` to the map, or only the name `only`.
    fn add_to_map(&mut self, slot: usize, only: Option<&str>) {
        let Facts {
            list,
            by_name,
            about_any_name,
            ..
        } = self;
        any_name(&list[slot], &mut |name| {
            match name {
                None => about_any_name.push(slot),
                Some(name) if only.is_none_or(|only| only == name.as_ref()) => {
                    by_name.entry(name.clone()).or_default().push(slot)
                }
                Some(_) => {}
            }
            false
        });
    }
}

impl std::ops::Deref for Facts {
    type Target = [Expr];

    fn deref(&self) -> &[Expr] {
        &self.list
    }
}

impl From<Vec<Expr>> for Facts {
    fn from(list: Vec<Expr>) -> Self {
        Facts {
            list,
            ..Facts::default()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::syntax::expr::{IdentifierExpr, RelationalOp, RelationalOpExpr};
    use crate::syntax::Span;

    fn name(name: &str) -> Expr {
        Expr::Identifier(IdentifierExpr::new(name.into(), Span::default()))
    }

    fn equal(a: &str, b: &str) -> Expr {
        Expr::RelationalOp(RelationalOpExpr::new(
            Box::new(name(a)),
            RelationalOp::Eq,
            Box::new(name(b)),
            Span::default(),
        ))
    }

    /// The facts, all of them in the map.
    fn in_map(list: Vec<Expr>) -> Facts {
        let mut facts = Facts::from(list);
        facts.add_new_facts_to_map();
        facts
    }

    #[test]
    fn a_rewrite_changes_only_the_facts_that_name_the_variable() {
        let list = vec![equal("x", "a"), equal("y", "b"), equal("c", "x")];
        for mut facts in [Facts::from(list.clone()), in_map(list)] {
            facts.rewrite_each_naming("x", |_| name("new"));
            assert_eq!(facts[..], [name("new"), equal("y", "b"), name("new")]);
        }
    }

    #[test]
    fn a_fact_goes_into_the_map_after_some_looks() {
        let mut facts = Facts::from(vec![equal("x", "a"), equal("y", "b")]);
        for _ in 0..LOOKS_BEFORE_MAP {
            facts.rewrite_each_naming("z", Expr::clone);
            assert_eq!(facts.indexed, 0);
        }
        facts.rewrite_each_naming("z", Expr::clone);
        assert_eq!(facts.indexed, 2);
        facts.rewrite_each_naming("x", |_| name("new"));
        assert_eq!(facts[..], [name("new"), equal("y", "b")]);
    }

    /// The map still has the place of the removed fact, and the new fact there is not in the map.
    #[test]
    fn a_rewrite_visits_a_new_fact_in_an_old_place_once() {
        let mut facts = in_map(vec![equal("a", "b"), equal("x", "b")]);
        facts.truncate(1);
        facts.push(equal("x", "c"));
        let visits = std::cell::Cell::new(0);
        facts.rewrite_each_naming("x", |fact| {
            visits.set(visits.get() + 1);
            fact.clone()
        });
        assert_eq!(visits.get(), 1);
    }

    #[test]
    fn a_rewrite_finds_the_names_that_an_earlier_rewrite_added() {
        let mut facts = in_map(vec![equal("x", "a")]);
        facts.rewrite_each_naming("x", |_| equal("old", "a"));
        facts.rewrite_each_naming("old", |_| equal("older", "a"));
        assert_eq!(facts[..], [equal("older", "a")]);
        facts.rewrite_each_naming("a", |_| no_fact());
        assert_eq!(facts[..], [no_fact()]);
    }

    #[test]
    fn a_rewrite_finds_a_fact_that_the_last_rewrite_did_not_change() {
        let mut facts = in_map(vec![equal("x", "a")]);
        facts.rewrite_each_naming("x", Expr::clone);
        facts.rewrite_each_naming("x", |_| name("new"));
        assert_eq!(facts[..], [name("new")]);
    }

    /// Each way to remove a fact must also forget that the map has it. Otherwise the map misses
    /// the new fact that takes its place.
    #[test]
    fn a_rewrite_finds_a_fact_in_the_place_of_a_removed_one() {
        let remove: [fn(&mut Facts); 3] = [
            |facts| facts.truncate(1),
            |facts| drop(facts.pop()),
            |facts| drop(facts.split_off(1)),
        ];
        for remove in remove {
            let mut facts = in_map(vec![equal("a", "b"), equal("x", "b")]);
            remove(&mut facts);
            facts.push(equal("y", "b"));
            facts.rewrite_each_naming("x", |_| panic!("no fact names `x` now"));
            facts.rewrite_each_naming("y", |_| name("new"));
            assert_eq!(facts[..], [equal("a", "b"), name("new")]);
        }
    }

    /// `expr_mentions` does not look inside a method call, so the fact may name any variable.
    #[test]
    fn a_fact_with_a_method_call_names_every_variable() {
        let call = Expr::MethodCall(crate::syntax::expr::MethodCallExpr::new(
            Box::new(name("v")),
            "len".into(),
            None,
            Vec::new(),
            Span::default(),
        ));
        let mut facts = in_map(vec![call, equal("y", "b")]);
        facts.rewrite_each_naming("unrelated", |_| no_fact());
        assert_eq!(facts[..], [no_fact(), equal("y", "b")]);
    }
}
