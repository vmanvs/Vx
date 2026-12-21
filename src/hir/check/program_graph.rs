//===- check/program_graph.rs - Vx Compiler --------------------*- Rust -*-===//
//
// Part of the Vx Project, under the Apache License v2.0 with LLVM Exceptions.
// See LICENSE for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// The program graph of one function: which step produces the bytes that another step reads
// (Vx#5534). `routes` and `spawn_regions` in `--diagnostics-json` say how many bytes each step
// moves. This pass connects those steps.
//
// The pass runs after the checker finished a function, on the checked body. It follows each
// placed tensor by its local ID, never by its name. It gives up on the whole function when it
// meets code it cannot follow, for the reason `region_traffic.rs` gives: a partial graph looks
// like a buffer that nothing reads, and a consumer cannot tell it from a true one.
//
//===----------------------------------------------------------------------===//

use super::super::*;
use crate::report::{CarriedEdge, FnProgramGraph, GraphEdge, GraphLoop, GraphNode, GraphNodeKind};
use crate::syntax::LocalId;
use std::collections::{BTreeMap, BTreeSet};

/// Where a variable that holds a placed tensor lives, and how big the tensor is.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct PlacedLocal {
    space: MemorySpace,
    device: Option<String>,
    bytes: Option<u64>,
    /// The variable is a `&mut` reference to the tensor, so a call it is passed to may write
    /// the tensor.
    mut_ref: bool,
}

type NodeId = usize;
type BufferId = usize;

/// How a buffer got its value when no node of the graph produced it.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Origin {
    Param(usize),
    Alloc { uninit: bool },
}

/// One placed tensor: a piece of memory, which several variables can name.
#[derive(Debug, Clone)]
struct Buffer {
    name: String,
    space: MemorySpace,
    device: Option<String>,
    bytes: Option<u64>,
    span: Span,
    /// The nodes that may have produced the bytes the buffer holds now. The flag is `true` when
    /// the node only may have produced them.
    producers: BTreeMap<NodeId, bool>,
    /// The value the buffer had before any node wrote it, while nothing read it yet. The flag
    /// is `true` when a node may have replaced that value since.
    origin: Option<(Origin, bool)>,
    /// A node of the graph wrote into the buffer.
    written: bool,
}

/// What the walk knows at one point of the function.
#[derive(Debug, Clone, Default)]
struct State {
    /// The buffers each placed variable may name.
    vars: BTreeMap<LocalId, BTreeSet<BufferId>>,
    buffers: BTreeMap<BufferId, Buffer>,
}

/// The state at one point, and whether the program can reach that point.
type Reached = (State, bool);

/// The placed buffers an expression gives, each with the variable it was read through.
#[derive(Debug, Default)]
struct Value {
    reads: Vec<(Option<LocalId>, BufferId)>,
    /// The node that made a new value, when the expression is a call or a `spawn` region.
    made_by: Option<NodeId>,
}

/// A host loop that the walk is inside.
struct LoopFrame {
    id: usize,
    /// Each read in the loop: the node that read, the variable it read through, the buffer.
    reads: Vec<(NodeId, Option<LocalId>, BufferId)>,
    breaks: Vec<State>,
    continues: Vec<State>,
}

/// What a `spawn` region does to the buffers from outside it.
#[derive(Default)]
struct RegionUse {
    reads: BTreeSet<(Option<LocalId>, BufferId)>,
    /// The buffers the region writes. The flag is `true` when the write may not happen or may
    /// go to another buffer.
    writes: BTreeMap<BufferId, bool>,
    routes: Vec<usize>,
    /// Views made inside the region, and the buffers each one may be part of.
    views: BTreeMap<LocalId, BTreeSet<BufferId>>,
    /// How many conditions the current statement is inside.
    depth: u32,
}

struct Walk<'w, 't> {
    tc: &'w TypeChecker<'t>,
    function: String,
    return_type: Type,
    /// The names of the variables of the function that hold a placed tensor.
    placed_names: BTreeSet<String>,
    nodes: Vec<GraphNode>,
    edges: BTreeMap<(NodeId, NodeId, BufferId), GraphEdge>,
    loops: Vec<GraphLoop>,
    frames: Vec<LoopFrame>,
    /// The `param` or `alloc` node of each buffer, once a read made one.
    origin_nodes: BTreeMap<BufferId, NodeId>,
    state: State,
    reachable: bool,
    /// The state at each `return`.
    exits: Vec<State>,
    next_buffer: BufferId,
    refusal: Option<String>,
}

impl TypeChecker<'_> {
    /// Records whether the variable `name` holds a placed tensor. Called for each variable the
    /// checker declares.
    pub(crate) fn note_placed_local(&mut self, name: &str, ty: &Type, local: Option<LocalId>) {
        if !self.traffic.build_program_graphs {
            return;
        }
        match (self.placed_local_of(ty), local) {
            (Some(placed), Some(local)) => {
                self.traffic.placed_locals.insert(local, placed);
            }
            (Some(_), None) => {
                self.traffic.placed_without_id.insert(name.to_string());
            }
            (None, Some(local)) => {
                self.traffic.placed_locals.remove(&local);
            }
            (None, None) => {}
        }
    }

    /// The space, device and size of a placed tensor type, a borrow of one, or the token of a
    /// `transfer_async` of one.
    fn placed_local_of(&self, ty: &Type) -> Option<PlacedLocal> {
        let mut_ref = matches!(ty, Type::Borrow { is_mut: true, .. });
        let ty = match ty {
            Type::Borrow { inner, .. } => inner.as_ref(),
            Type::GenericInstance(base, args)
                if matches!(base.as_ref(), Type::Struct(n, _) if n.as_ref() == "Token")
                    && args.len() == 1 =>
            {
                &args[0]
            }
            _ => ty,
        };
        let space = self.placed_space(ty)?;
        let device = match (ty.placement(), ty) {
            (Some(p), _) => self.device_end(&p.topology),
            (None, Type::Pinned(_, top)) => self.device_end(top),
            _ => crate::hir::decl_check::DeviceEnd::None,
        };
        let bytes = Self::tensor_of(ty)
            .and_then(|(elem, dims)| crate::hir::memory::static_tensor_bytes(elem, dims));
        Some(PlacedLocal {
            space,
            device: device.fixed_name().map(str::to_string),
            bytes,
            mut_ref,
        })
    }

    /// Builds the program graph of `func`, which the checker has just finished.
    pub(crate) fn build_program_graph(&self, func: &Function) -> FnProgramGraph {
        let mut placed_names: BTreeSet<String> =
            self.traffic.placed_without_id.iter().cloned().collect();
        for local in self.traffic.placed_locals.keys() {
            if let Some(info) = func.locals.get(local.0 as usize) {
                placed_names.insert(info.name.to_string());
            }
        }
        let mut walk = Walk {
            tc: self,
            function: func.name.to_string(),
            return_type: func.return_type.clone(),
            placed_names,
            nodes: Vec::new(),
            edges: BTreeMap::new(),
            loops: Vec::new(),
            frames: Vec::new(),
            origin_nodes: BTreeMap::new(),
            state: State::default(),
            reachable: true,
            exits: Vec::new(),
            next_buffer: 0,
            refusal: None,
        };
        walk.function_body(func);
        walk.finish()
    }
}

impl Walk<'_, '_> {
    /// Gives up on the edges of the function. The first reason is the one reported.
    fn refuse(&mut self, why: impl Into<String>) {
        if self.refusal.is_none() {
            self.refusal = Some(why.into());
        }
    }

    fn placed(&self, local: LocalId) -> Option<&PlacedLocal> {
        self.tc.traffic.placed_locals.get(&local)
    }

    fn function_body(&mut self, func: &Function) {
        let mut out_params = Vec::new();
        for (i, (name, ty)) in func.params.iter().enumerate() {
            let Some(local) = func.param_local(i) else {
                continue;
            };
            let Some(placed) = self.placed(local).cloned() else {
                continue;
            };
            let b = self.new_buffer(name.as_ref(), &placed, func.span);
            self.buffer_mut(b).origin = Some((Origin::Param(i), false));
            self.state.vars.insert(local, BTreeSet::from([b]));
            if matches!(ty, Type::Borrow { is_mut: true, .. }) {
                out_params.push((i, name.to_string(), b));
            }
        }
        let returns_a_value = !crate::syntax::is_void_ty(&func.return_type);
        let (body, tail) = match func.body.split_last() {
            Some((Statement::ExprStmt(e), rest)) if !e.has_semi && returns_a_value => {
                (rest, Some(e))
            }
            _ => (&func.body[..], None),
        };
        self.stmts(body);
        if let Some(e) = tail {
            self.return_value(Some(&e.expr), e.span);
        }
        if self.reachable {
            self.exits.push(self.state.clone());
        }
        let Some(end) = merge_all(std::mem::take(&mut self.exits)) else {
            return;
        };
        // A `&mut` parameter that the function wrote gives its bytes back to the caller.
        self.state = end;
        self.frames.clear();
        for (i, name, b) in out_params {
            if !self.state.buffers[&b].written {
                continue;
            }
            let reads = vec![(None, b)];
            self.make_origins(&reads);
            let buf = &self.state.buffers[&b];
            let (space, device) = (buf.space.clone(), buf.device.clone());
            let node = self.add_node(GraphNodeKind::ParamOut, func.span, |n| {
                n.space = Some(space);
                n.device = device;
                n.name = Some(name);
                n.param_index = Some(i);
            });
            self.link(node, &reads, false);
        }
    }

    fn new_buffer(&mut self, name: &str, placed: &PlacedLocal, span: Span) -> BufferId {
        let b = self.next_buffer;
        self.next_buffer += 1;
        self.state.buffers.insert(
            b,
            Buffer {
                name: name.to_string(),
                space: placed.space.clone(),
                device: placed.device.clone(),
                bytes: placed.bytes,
                span,
                producers: BTreeMap::new(),
                origin: None,
                written: false,
            },
        );
        b
    }

    fn buffer_mut(&mut self, b: BufferId) -> &mut Buffer {
        self.state
            .buffers
            .get_mut(&b)
            .expect("a buffer of the program graph is in the state")
    }

    /// Adds a node. `fill` sets the fields that only some kinds of node have.
    fn add_node(
        &mut self,
        kind: GraphNodeKind,
        span: Span,
        fill: impl FnOnce(&mut GraphNode),
    ) -> NodeId {
        let in_loop = !matches!(kind, GraphNodeKind::Param | GraphNodeKind::Alloc);
        let mut node = GraphNode {
            kind,
            topology: None,
            space: None,
            device: None,
            line: span.line,
            column: span.column,
            loop_id: if in_loop {
                self.frames.last().map(|f| f.id)
            } else {
                None
            },
            route_index: None,
            spawn_region_index: None,
            route_indices: Vec::new(),
            callee: None,
            name: None,
            param_index: None,
        };
        fill(&mut node);
        self.nodes.push(node);
        self.nodes.len() - 1
    }

    /// Makes the `param` or `alloc` node of each buffer in `reads` that still has its first
    /// value. Called before the node that reads them, so that every edge goes forward.
    fn make_origins(&mut self, reads: &[(Option<LocalId>, BufferId)]) {
        for &(_, b) in reads {
            let Some((origin, may)) = self.state.buffers[&b].origin else {
                continue;
            };
            let node = match self.origin_nodes.get(&b) {
                Some(&node) => node,
                None => {
                    let buf = &self.state.buffers[&b];
                    let (name, space, device, span) = (
                        buf.name.clone(),
                        buf.space.clone(),
                        buf.device.clone(),
                        buf.span,
                    );
                    let kind = match origin {
                        Origin::Param(_) => GraphNodeKind::Param,
                        Origin::Alloc { .. } => GraphNodeKind::Alloc,
                    };
                    let node = self.add_node(kind, span, |n| {
                        n.space = Some(space);
                        n.device = device;
                        n.name = Some(name);
                        if let Origin::Param(i) = origin {
                            n.param_index = Some(i);
                        }
                    });
                    self.origin_nodes.insert(b, node);
                    node
                }
            };
            let buf = self.buffer_mut(b);
            buf.origin = None;
            let entry = buf.producers.entry(node).or_insert(may);
            *entry = *entry && may;
        }
    }

    /// Adds an edge from each producer of each buffer in `reads` to the node `to`.
    fn link(&mut self, to: NodeId, reads: &[(Option<LocalId>, BufferId)], may: bool) {
        for &(via, b) in reads {
            for frame in &mut self.frames {
                frame.reads.push((to, via, b));
            }
            let buf = &self.state.buffers[&b];
            for (&from, &producer_may) in &buf.producers {
                if from == to {
                    continue;
                }
                assert!(
                    from < to,
                    "an edge of the program graph of `{}` goes back, from node {from} to node {to}",
                    self.function
                );
                let edge = GraphEdge {
                    from,
                    to,
                    buffer: buf.name.clone(),
                    space: buf.space.clone(),
                    device: buf.device.clone(),
                    buffer_bytes: buf.bytes,
                    may: producer_may || may,
                };
                let may = edge.may;
                self.edges
                    .entry((from, to, b))
                    .and_modify(|e| e.may = e.may && may)
                    .or_insert(edge);
            }
        }
    }

    /// The node `node` writes into `b`. Unless the write replaces a value that nobody could
    /// read, the bytes from before stay: a write may change only some of the elements.
    fn write(&mut self, b: BufferId, node: NodeId, may: bool) {
        let buf = self.buffer_mut(b);
        buf.written = true;
        let fresh = matches!(buf.origin, Some((Origin::Alloc { uninit: true }, false)));
        if !may && fresh && buf.producers.is_empty() {
            buf.origin = None;
        } else {
            for producer_may in buf.producers.values_mut() {
                *producer_may = true;
            }
            if let Some((_, origin_may)) = &mut buf.origin {
                *origin_may = true;
            }
        }
        buf.producers.insert(node, may);
    }

    fn stmts(&mut self, stmts: &[Statement]) {
        for s in stmts {
            self.stmt(s);
        }
    }

    fn stmt(&mut self, s: &Statement) {
        match s {
            Statement::LetDecl(l) => {
                let Some(local) = l.local else {
                    if self.placed_names.contains(l.name.as_ref())
                        && self.tc.traffic.placed_without_id.contains(l.name.as_ref())
                    {
                        self.refuse(format!(
                            "the variable `{}` holds a placed tensor but has no local ID",
                            l.name
                        ));
                    }
                    let v = self.eval(&l.expr);
                    self.drop_value(v, "a variable that the graph cannot follow");
                    return;
                };
                self.bind(local, l.name.as_ref(), &l.expr, l.span);
            }
            Statement::Assign(a) => match &a.lhs {
                Expr::Identifier(id)
                    if id.local.is_some_and(|l| {
                        self.placed(l).is_some() || self.state.vars.contains_key(&l)
                    }) =>
                {
                    let local = id.local.expect("checked above");
                    self.bind(local, id.name.as_ref(), &a.rhs, a.span);
                }
                lhs => {
                    if self.mentions_placed(lhs) {
                        self.refuse("host code writes into a placed tensor");
                    }
                    let v = self.eval(&a.rhs);
                    self.drop_value(v, "a place that the graph cannot follow");
                }
            },
            Statement::CompoundAssign(a) => {
                if self.mentions_placed(&a.lhs) || self.mentions_placed(&a.rhs) {
                    self.refuse("host code computes with a placed tensor");
                }
            }
            Statement::ExprStmt(e) => self.eval_discarded(&e.expr),
            Statement::Return(r) => self.return_value(r.expr.as_ref(), r.span),
            Statement::Assert(a) => {
                if self.mentions_placed(&a.expr) {
                    self.refuse("an `assert` on the host reads a placed tensor");
                }
            }
            Statement::ForLoop(f) => {
                if self.mentions_placed(&f.iterable) {
                    self.refuse("a host loop goes over a placed tensor");
                }
                let trip = self.tc.region_trip_count(&f.iterable);
                self.host_loop(&f.body, trip, true, f.span);
            }
            Statement::Loop(l) => self.host_loop(&l.body, None, false, l.span),
            Statement::Break(_) => {
                if let Some(frame) = self.frames.last_mut() {
                    frame.breaks.push(self.state.clone());
                }
                self.reachable = false;
            }
            Statement::Continue(_) => {
                if let Some(frame) = self.frames.last_mut() {
                    frame.continues.push(self.state.clone());
                }
                self.reachable = false;
            }
            Statement::MacroCall(_) => {
                if !self.placed_names.is_empty() {
                    self.refuse("a macro call that the graph cannot read");
                }
            }
            Statement::Drop(_) | Statement::Error(_) => {}
        }
    }

    /// `let x = init` or `x = init`, where `local` is the variable `x`.
    fn bind(&mut self, local: LocalId, name: &str, init: &Expr, span: Span) {
        let first_new = self.next_buffer;
        let v = self.eval(init);
        let Some(placed) = self.placed(local).cloned() else {
            self.drop_value(v, "a variable that is not a placed tensor");
            return;
        };
        let bufs: BTreeSet<BufferId> = if !v.reads.is_empty() {
            v.reads.iter().map(|&(_, b)| b).collect()
        } else if let Some(node) = v.made_by {
            let b = self.new_buffer(name, &placed, span);
            self.buffer_mut(b).producers.insert(node, false);
            BTreeSet::from([b])
        } else {
            match self.made_without_inputs(init, name, &placed, span) {
                Some(b) => BTreeSet::from([b]),
                None => return,
            }
        };
        // A buffer that this statement made takes the name of its variable.
        for &b in &bufs {
            if b >= first_new {
                self.buffer_mut(b).name = name.to_string();
            }
        }
        self.state.vars.insert(local, bufs);
    }

    /// A placed value that reads no placed tensor: a tensor that the program makes, or what a
    /// call returns.
    fn made_without_inputs(
        &mut self,
        init: &Expr,
        name: &str,
        placed: &PlacedLocal,
        span: Span,
    ) -> Option<BufferId> {
        let Expr::FunctionCall(c) = crate::syntax::bare_unsafe_value(init) else {
            self.refuse(format!(
                "the placed variable `{name}` gets its value from code that the graph cannot \
                 follow"
            ));
            return None;
        };
        let b = self.new_buffer(name, placed, span);
        if c.name.as_ref().starts_with("Tensor") {
            let uninit = c.name.as_ref().ends_with("uninit");
            self.buffer_mut(b).origin = Some((Origin::Alloc { uninit }, false));
        } else {
            let callee = c.name.to_string();
            let topology = self.tc.active_topology.display_name();
            let node = self.add_node(GraphNodeKind::Call, c.span, |n| {
                n.callee = Some(callee);
                n.topology = Some(topology);
            });
            self.buffer_mut(b).producers.insert(node, false);
        }
        Some(b)
    }

    /// A value that the graph does not keep. It must not hold a placed tensor.
    fn drop_value(&mut self, v: Value, place: &str) {
        if !v.reads.is_empty() {
            self.refuse(format!("a placed tensor goes into {place}"));
        }
    }

    fn return_value(&mut self, e: Option<&Expr>, span: Span) {
        if let Some(e) = e {
            let first_new = self.next_buffer;
            let v = self.eval(e);
            let mut reads = v.reads;
            if let (true, Some(node)) = (reads.is_empty(), v.made_by) {
                // A call or a region that makes the returned value directly.
                if let Some(placed) = self.tc.placed_local_of(&self.return_type) {
                    let b = self.new_buffer("", &placed, span);
                    self.buffer_mut(b).producers.insert(node, false);
                    reads.push((None, b));
                }
            }
            if !reads.is_empty() {
                for &(_, b) in &reads {
                    if b >= first_new {
                        self.buffer_mut(b).name = "return".to_string();
                    }
                }
                self.make_origins(&reads);
                let buf = &self.state.buffers[&reads[0].1];
                let (space, device) = (buf.space.clone(), buf.device.clone());
                let node = self.add_node(GraphNodeKind::Return, span, |n| {
                    n.space = Some(space);
                    n.device = device;
                });
                self.link(node, &reads, false);
            }
        }
        self.exits.push(self.state.clone());
        self.reachable = false;
    }

    /// Whether `e` names a variable that holds a placed tensor.
    fn mentions_placed(&self, e: &Expr) -> bool {
        let mut found = false;
        crate::syntax::expr::visit_expr(e, &mut |x| match x {
            Expr::Identifier(id) => {
                found |= match id.local {
                    Some(l) => self.placed(l).is_some() || self.state.vars.contains_key(&l),
                    None => self.placed_names.contains(id.name.as_ref()),
                };
            }
            Expr::MacroCall(_) => found |= !self.placed_names.is_empty(),
            _ => {}
        });
        found
    }

    /// The placed buffers `e` gives. Creates the nodes of the steps inside it.
    fn eval(&mut self, e: &Expr) -> Value {
        match e {
            Expr::Identifier(id) => match id.local {
                Some(l) => match self.state.vars.get(&l) {
                    Some(bufs) => Value {
                        reads: bufs.iter().map(|&b| (Some(l), b)).collect(),
                        made_by: None,
                    },
                    None => {
                        if self.placed(l).is_some() {
                            self.refuse(format!(
                                "the placed variable `{}` gets its value where the graph cannot \
                                 see it",
                                id.name
                            ));
                        }
                        Value::default()
                    }
                },
                None => {
                    if self.placed_names.contains(id.name.as_ref()) {
                        self.refuse(format!(
                            "a use of the placed variable `{}` has no local ID",
                            id.name
                        ));
                    }
                    Value::default()
                }
            },
            Expr::Borrow(b) => self.eval(&b.expr),
            Expr::Transfer(t) => self.transfer(t),
            Expr::SpawnOn(s) => self.spawn(s),
            Expr::FunctionCall(c) => self.call(c),
            Expr::UnsafeBlock(u) if u.task.is_none() => {
                self.stmts(&u.stmts);
                match &u.ret {
                    Some(r) => self.eval(r),
                    None => Value::default(),
                }
            }
            Expr::If(_) | Expr::Match(_) => self.choice(e, true),
            other => {
                if self.mentions_placed(other) {
                    self.refuse(format!(
                        "host code reads a placed tensor in {}",
                        expression_kind(other)
                    ));
                }
                Value::default()
            }
        }
    }

    /// An expression whose value the program does not use.
    fn eval_discarded(&mut self, e: &Expr) {
        match e {
            Expr::If(_) | Expr::Match(_) => {
                self.choice(e, false);
            }
            _ => {
                let _ = self.eval(e);
            }
        }
    }

    /// An `if` or a `match`. With `used`, the program uses the value that an arm ends with.
    fn choice(&mut self, e: &Expr, used: bool) -> Value {
        match e {
            Expr::If(i) => {
                if self.mentions_placed(&i.cond) {
                    self.refuse("an `if` on the host reads a placed tensor");
                }
                if i.is_comptime {
                    // The checker kept one arm and emptied the other.
                    let a = self.block_value(&i.then_block, used);
                    let b = match &i.else_block {
                        Some(e) => self.block_value(e, used),
                        None => Value::default(),
                    };
                    self.no_chosen_value(&[a, b]);
                    return Value::default();
                }
                let arms: Vec<&[Statement]> = std::iter::once(&i.then_block[..])
                    .chain(i.else_block.as_deref())
                    .collect();
                self.branches(&arms, i.else_block.is_none(), used);
            }
            Expr::Match(m) => {
                if self.mentions_placed(&m.expr) {
                    self.refuse("a `match` on the host reads a placed tensor");
                }
                let arms: Vec<&[Statement]> = m.arms.iter().map(|a| &a.body[..]).collect();
                self.branches(&arms, false, used);
            }
            _ => unreachable!("only an `if` or a `match` chooses"),
        }
        Value::default()
    }

    /// Walks a block and gives the value it ends with. Without `used`, the program does not
    /// use that value, so the block gives no value.
    fn block_value(&mut self, stmts: &[Statement], used: bool) -> Value {
        match stmts.split_last() {
            Some((Statement::ExprStmt(e), rest)) if !e.has_semi => {
                self.stmts(rest);
                if used {
                    self.eval(&e.expr)
                } else {
                    self.eval_discarded(&e.expr);
                    Value::default()
                }
            }
            _ => {
                self.stmts(stmts);
                Value::default()
            }
        }
    }

    /// An `if` or a `match` may not choose between placed values: the graph would need a
    /// node for the choice.
    fn no_chosen_value(&mut self, values: &[Value]) {
        if values
            .iter()
            .any(|v| !v.reads.is_empty() || v.made_by.is_some())
        {
            self.refuse("an `if` or a `match` chooses between placed values");
        }
    }

    /// Walks each arm from the same state, and joins the states where the arms end. With
    /// `may_skip`, the program can also skip all the arms. `used` is as for `choice`.
    fn branches(&mut self, arms: &[&[Statement]], may_skip: bool, used: bool) {
        let before: Reached = (self.state.clone(), self.reachable);
        let mut ends: Vec<Reached> = Vec::new();
        let mut values = Vec::new();
        for arm in arms {
            self.state = before.0.clone();
            self.reachable = before.1;
            values.push(self.block_value(arm, used));
            ends.push((std::mem::take(&mut self.state), self.reachable));
        }
        self.no_chosen_value(&values);
        if may_skip {
            ends.push(before.clone());
        }
        let reached: Vec<State> = ends
            .iter()
            .filter(|(_, r)| *r)
            .map(|(s, _)| s.clone())
            .collect();
        match merge_all(reached) {
            Some(s) => {
                self.state = s;
                self.reachable = true;
            }
            None => {
                self.state = before.0;
                self.reachable = false;
            }
        }
    }

    /// A host `for` (with `is_for`) or `loop`. The body is walked once, so the edges stay a
    /// DAG. A buffer that one pass writes and a later pass reads is listed in `carried`.
    fn host_loop(&mut self, body: &[Statement], trip: Option<u64>, is_for: bool, span: Span) {
        let id = self.loops.len();
        self.loops.push(GraphLoop {
            parent: self.frames.last().map(|f| f.id),
            trip_count: trip,
            line: span.line,
            column: span.column,
            carried: Vec::new(),
        });
        let before = self.state.clone();
        let reachable_before = self.reachable;
        self.frames.push(LoopFrame {
            id,
            reads: Vec::new(),
            breaks: Vec::new(),
            continues: Vec::new(),
        });
        self.stmts(body);
        let frame = self.frames.pop().expect("the loop pushed a frame");
        let mut pass_ends = frame.continues;
        if self.reachable {
            pass_ends.push(self.state.clone());
        }
        let pass_end = merge_all(pass_ends);
        if let (Some(end), false) = (&pass_end, matches!(trip, Some(0) | Some(1))) {
            self.carried(id, &frame.reads, end);
        }
        let mut exits = frame.breaks;
        if is_for {
            exits.extend(pass_end);
            if trip.is_none_or(|n| n == 0) {
                exits.push(before.clone());
            }
        }
        match merge_all(exits) {
            Some(s) => {
                self.state = s;
                self.reachable = reachable_before;
            }
            None => {
                self.state = before;
                self.reachable = false;
            }
        }
    }

    /// The reads of the loop `id` that the next pass makes from bytes that this pass
    /// produced.
    fn carried(&mut self, id: usize, reads: &[(NodeId, Option<LocalId>, BufferId)], end: &State) {
        let mut found: BTreeMap<(NodeId, NodeId, BufferId), CarriedEdge> = BTreeMap::new();
        for &(to, via, b) in reads {
            let next: BTreeSet<BufferId> = via
                .and_then(|l| end.vars.get(&l).cloned())
                .unwrap_or_else(|| BTreeSet::from([b]));
            for nb in next {
                let Some(buf) = end.buffers.get(&nb) else {
                    continue;
                };
                for &from in buf.producers.keys() {
                    if from >= to && self.in_loop(from, id) {
                        found.entry((from, to, nb)).or_insert_with(|| CarriedEdge {
                            from,
                            to,
                            buffer: buf.name.clone(),
                            space: buf.space.clone(),
                            device: buf.device.clone(),
                            buffer_bytes: buf.bytes,
                        });
                    }
                }
            }
        }
        self.loops[id].carried = found.into_values().collect();
    }

    /// Whether the node `n` is inside the loop `id`, directly or in a loop inside it.
    fn in_loop(&self, n: NodeId, id: usize) -> bool {
        let mut at = self.nodes[n].loop_id;
        while let Some(l) = at {
            if l == id {
                return true;
            }
            at = self.loops[l].parent;
        }
        false
    }

    /// One hop of a `transfer` on the host.
    fn transfer(&mut self, t: &TransferExpr) -> Value {
        let source = self.eval(&t.expr);
        if source.reads.is_empty() && source.made_by.is_some() {
            self.refuse("a `transfer` moves the result of a call or a region directly");
        }
        let Some(index) = t.route_index else {
            self.refuse(format!(
                "the `transfer` at line {} has no record in `routes`",
                t.span.line
            ));
            return Value::default();
        };
        if !self.owns_route(index) {
            return Value::default();
        }
        let route = &self.tc.traffic.staging_routes[index];
        let placed = PlacedLocal {
            space: t.space.clone(),
            device: route.target_device.clone(),
            bytes: route.bytes,
            mut_ref: false,
        };
        let name = source
            .reads
            .first()
            .map(|&(_, b)| self.state.buffers[&b].name.clone())
            .unwrap_or_default();
        self.make_origins(&source.reads);
        let topology = t.device.as_ref().map(|d| d.display_name());
        let node = self.add_node(GraphNodeKind::Transfer, t.span, |n| {
            n.space = Some(placed.space.clone());
            n.device = placed.device.clone();
            n.topology = topology;
            n.route_index = Some(index);
        });
        self.link(node, &source.reads, false);
        let b = self.new_buffer(&name, &placed, t.span);
        self.buffer_mut(b).producers.insert(node, false);
        Value {
            reads: vec![(None, b)],
            made_by: Some(node),
        }
    }

    /// Whether this function recorded route `index`. A body that the compiler copied after a
    /// check can hold the index of a route of another function.
    fn owns_route(&mut self, index: usize) -> bool {
        let owned =
            (self.tc.traffic.route_functions.get(index)).is_some_and(|f| *f == self.function);
        if !owned {
            self.refuse(format!(
                "route {index} in `routes` belongs to another function"
            ));
        }
        owned
    }

    /// A call on the host. It is a node when it reads or changes a placed tensor.
    fn call(&mut self, c: &FunctionCallExpr) -> Value {
        let mut reads = Vec::new();
        let mut changed = Vec::new();
        for a in &c.args {
            // `&mut x`, or a `&mut` reference that the function passes on.
            let (v, by_mut) = match a {
                Expr::Borrow(b) if b.is_mut => (self.eval(&b.expr), true),
                Expr::Identifier(id) => {
                    let passes_mut = id
                        .local
                        .and_then(|l| self.placed(l))
                        .is_some_and(|p| p.mut_ref);
                    (self.eval(a), passes_mut)
                }
                _ => (self.eval(a), false),
            };
            if v.reads.is_empty() && v.made_by.is_some() {
                self.refuse("the result of a call or a region goes directly into another call");
            }
            for read in v.reads {
                if by_mut {
                    changed.push(read);
                } else {
                    reads.push(read);
                }
            }
        }
        if reads.is_empty() && changed.is_empty() {
            return Value::default();
        }
        self.make_origins(&reads);
        self.make_origins(&changed);
        let callee = c.name.to_string();
        let topology = self.tc.active_topology.display_name();
        let node = self.add_node(GraphNodeKind::Call, c.span, |n| {
            n.callee = Some(callee);
            n.topology = Some(topology);
        });
        self.link(node, &reads, false);
        // A call that borrows a tensor with `&mut` may read it, and may write it.
        self.link(node, &changed, true);
        for &(_, b) in &changed {
            self.write(b, node, true);
        }
        Value {
            reads: Vec::new(),
            made_by: Some(node),
        }
    }

    /// A `spawn` region on the host. Its reads link to the producers from before the region,
    /// and then its writes make the region a producer.
    fn spawn(&mut self, s: &SpawnOnExpr) -> Value {
        let Some(index) = s.region_index else {
            self.refuse("a `spawn` region has no record in `spawn_regions`");
            return Value::default();
        };
        let owned =
            (self.tc.traffic.spawn_regions.get(index)).is_some_and(|r| r.function == self.function);
        if !owned {
            self.refuse(format!(
                "spawn region {index} in `spawn_regions` belongs to another function"
            ));
            return Value::default();
        }
        let mut region = RegionUse::default();
        self.region_stmts(&s.stmts, &mut region);
        if let Some(r) = &s.ret {
            self.region_expr(r, &mut region);
        }
        let reads: Vec<(Option<LocalId>, BufferId)> = region.reads.iter().copied().collect();
        self.make_origins(&reads);
        let topology = if s.top == Topology::Current {
            self.tc.active_topology.display_name()
        } else {
            s.top.display_name()
        };
        let routes = region.routes.clone();
        let node = self.add_node(GraphNodeKind::Spawn, s.span, |n| {
            n.topology = Some(topology);
            n.spawn_region_index = Some(index);
            n.route_indices = routes;
        });
        self.link(node, &reads, false);
        for (&b, &may) in &region.writes {
            self.write(b, node, may);
        }
        // `let t = spawn on(..) { ..; x }` hands out `x`, a tensor from outside the region.
        if let Some(Expr::Identifier(id)) = s.ret.as_deref() {
            if let Some(bufs) = id.local.and_then(|l| self.state.vars.get(&l)) {
                return Value {
                    reads: bufs.iter().map(|&b| (id.local, b)).collect(),
                    made_by: None,
                };
            }
        }
        Value {
            reads: Vec::new(),
            made_by: Some(node),
        }
    }

    /// The buffers from outside the region that the variable `id` names inside it.
    fn region_names(&self, id: &IdentifierExpr, region: &RegionUse) -> Option<BTreeSet<BufferId>> {
        let l = id.local?;
        region
            .views
            .get(&l)
            .or_else(|| self.state.vars.get(&l))
            .cloned()
    }

    fn region_stmts(&mut self, stmts: &[Statement], region: &mut RegionUse) {
        for s in stmts {
            match s {
                Statement::LetDecl(l) => {
                    let is_view = self.tc.borrow.view_owners_by_let.contains_key(&l.span)
                        || matches!(
                            crate::syntax::bare_unsafe_value(&l.expr),
                            Expr::Identifier(_) | Expr::Borrow(_)
                        );
                    if !is_view {
                        self.region_expr(&l.expr, region);
                        continue;
                    }
                    // A view reads nothing when it is made. A later use of it reads, or
                    // writes, each buffer it may be part of.
                    let mut owners = BTreeSet::new();
                    crate::syntax::expr::visit_expr(&l.expr, &mut |x| {
                        if let Expr::Identifier(id) = x {
                            if let Some(bufs) = self.region_names(id, region) {
                                owners.extend(bufs);
                            }
                        }
                    });
                    if owners.is_empty() {
                        self.region_expr(&l.expr, region);
                    } else if let Some(local) = l.local {
                        region.views.insert(local, owners);
                    } else {
                        self.refuse("a view inside a `spawn` region has no local ID");
                    }
                }
                Statement::Assign(a) => {
                    self.region_target(&a.lhs, false, region);
                    self.region_expr(&a.rhs, region);
                }
                Statement::CompoundAssign(a) => {
                    self.region_target(&a.lhs, true, region);
                    self.region_expr(&a.rhs, region);
                }
                Statement::ExprStmt(e) => self.region_expr(&e.expr, region),
                Statement::Return(r) => {
                    if let Some(e) = &r.expr {
                        self.region_expr(e, region);
                    }
                }
                Statement::Assert(a) => self.region_expr(&a.expr, region),
                Statement::ForLoop(f) => {
                    self.region_expr(&f.iterable, region);
                    let maybe_skipped = self
                        .tc
                        .region_trip_count(&f.iterable)
                        .is_none_or(|n| n == 0);
                    region.depth += u32::from(maybe_skipped);
                    self.region_stmts(&f.body, region);
                    region.depth -= u32::from(maybe_skipped);
                }
                Statement::Loop(l) => {
                    region.depth += 1;
                    self.region_stmts(&l.body, region);
                    region.depth -= 1;
                }
                Statement::MacroCall(_) => {
                    if !self.placed_names.is_empty() {
                        self.refuse("a macro call inside a `spawn` region");
                    }
                }
                Statement::Break(_)
                | Statement::Continue(_)
                | Statement::Drop(_)
                | Statement::Error(_) => {}
            }
        }
    }

    /// The left side of an assignment inside a region. `also_reads` is true for `+=` and the
    /// like, which read the element before they write it.
    fn region_target(&mut self, lhs: &Expr, also_reads: bool, region: &mut RegionUse) {
        let mut base = lhs;
        while let Expr::IndexAccess(ix) = base {
            self.region_expr(&ix.index, region);
            base = &ix.base;
        }
        let bufs = match base {
            Expr::Identifier(id) => self.region_names(id, region),
            other => {
                if self.mentions_placed(other) {
                    self.refuse(
                        "a `spawn` region writes a placed tensor through a field or a pointer",
                    );
                }
                None
            }
        };
        let Some(bufs) = bufs else {
            return;
        };
        if std::ptr::eq(base, lhs) {
            self.refuse("a `spawn` region gives a new value to a whole placed variable");
            return;
        }
        let Expr::Identifier(id) = base else {
            unreachable!("only a variable names buffers")
        };
        let may = region.depth > 0 || bufs.len() > 1;
        for b in bufs {
            if also_reads {
                region.reads.insert((id.local, b));
            }
            let entry = region.writes.entry(b).or_insert(may);
            *entry = *entry && may;
        }
    }

    /// The reads of an expression inside a region.
    fn region_expr(&mut self, e: &Expr, region: &mut RegionUse) {
        crate::syntax::expr::visit_expr_pruned(e, &mut |x| match x {
            Expr::Identifier(id) => {
                match self.region_names(id, region) {
                    Some(bufs) => {
                        for b in bufs {
                            region.reads.insert((id.local, b));
                        }
                    }
                    None => {
                        if id.local.is_none() && self.placed_names.contains(id.name.as_ref()) {
                            self.refuse(format!(
                                "a use of the placed variable `{}` has no local ID",
                                id.name
                            ));
                        }
                    }
                }
                false
            }
            Expr::Transfer(t) => {
                match t.route_index {
                    Some(index) => {
                        if self.owns_route(index) {
                            region.routes.push(index);
                        }
                    }
                    None => self.refuse(format!(
                        "the `transfer` at line {} in a `spawn` region has no record in `routes`",
                        t.span.line
                    )),
                }
                true
            }
            Expr::SpawnOn(_) => {
                self.refuse("a `spawn` region holds another `spawn` region");
                false
            }
            Expr::If(i) => {
                self.region_expr(&i.cond, region);
                region.depth += 1;
                self.region_stmts(&i.then_block, region);
                if let Some(b) = &i.else_block {
                    self.region_stmts(b, region);
                }
                region.depth -= 1;
                false
            }
            Expr::Match(m) => {
                self.region_expr(&m.expr, region);
                region.depth += 1;
                for arm in &m.arms {
                    self.region_stmts(&arm.body, region);
                }
                region.depth -= 1;
                false
            }
            Expr::UnsafeBlock(u) if u.task.is_none() => {
                self.region_stmts(&u.stmts, region);
                if let Some(r) = &u.ret {
                    self.region_expr(r, region);
                }
                false
            }
            Expr::FunctionCall(c) => {
                for a in &c.args {
                    match a {
                        // A call that borrows a tensor with `&mut` may read and write it.
                        Expr::Borrow(b) if b.is_mut => {
                            self.region_target_of_borrow(&b.expr, region)
                        }
                        Expr::Identifier(id)
                            if id
                                .local
                                .and_then(|l| self.placed(l))
                                .is_some_and(|p| p.mut_ref) =>
                        {
                            self.region_target_of_borrow(a, region)
                        }
                        _ => self.region_expr(a, region),
                    }
                }
                false
            }
            Expr::MethodCall(m) => {
                // A method may change the tensor it is called on, so it may write it too.
                self.region_target_of_borrow(&m.base, region);
                for a in &m.args {
                    self.region_expr(a, region);
                }
                false
            }
            Expr::Closure(_)
            | Expr::TaskBlock(_)
            | Expr::UnsafeBlock(_)
            | Expr::InlineMlir(_)
            | Expr::MacroCall(_) => {
                if self.mentions_placed(x) {
                    self.refuse(format!(
                        "a `spawn` region uses a placed tensor in {}",
                        expression_kind(x)
                    ));
                }
                false
            }
            _ => true,
        });
    }

    /// `e` is borrowed with `&mut`, or is the receiver of a method: the code may read and
    /// write each buffer it names.
    fn region_target_of_borrow(&mut self, e: &Expr, region: &mut RegionUse) {
        self.region_expr(e, region);
        let mut base = e;
        while let Expr::IndexAccess(ix) = base {
            base = &ix.base;
        }
        if let Expr::Identifier(id) = base {
            if let Some(bufs) = self.region_names(id, region) {
                for b in bufs {
                    region.writes.entry(b).or_insert(true);
                }
            }
        }
    }

    /// The graph of the function, with no edges when the walk gave up.
    fn finish(mut self) -> FnProgramGraph {
        // Keep the loops that hold a node, and the loops around them.
        let mut keep = vec![false; self.loops.len()];
        for n in &self.nodes {
            let mut at = n.loop_id;
            while let Some(l) = at {
                keep[l] = true;
                at = self.loops[l].parent;
            }
        }
        let mut new_id = vec![None; self.loops.len()];
        let mut loops = Vec::new();
        for (i, l) in self.loops.iter().enumerate() {
            if keep[i] {
                new_id[i] = Some(loops.len());
                let mut l = l.clone();
                l.parent = l.parent.and_then(|p| new_id[p]);
                loops.push(l);
            }
        }
        for n in &mut self.nodes {
            n.loop_id = n.loop_id.and_then(|l| new_id[l]);
        }
        let edges = match self.refusal {
            Some(_) => {
                for l in &mut loops {
                    l.carried.clear();
                }
                None
            }
            None => Some(self.edges.into_values().collect()),
        };
        FnProgramGraph {
            function: self.function,
            nodes: self.nodes,
            edges,
            loops,
            edges_absent_reason: self.refusal,
        }
    }
}

/// Joins the states of several paths that meet. A producer or a first value that only some
/// paths have becomes one that may have produced the bytes. `None` when no path is given.
fn merge_all(states: Vec<State>) -> Option<State> {
    let mut states = states.into_iter();
    let mut out = states.next()?;
    for s in states {
        out = merge(out, s);
    }
    Some(out)
}

fn merge(a: State, b: State) -> State {
    let mut out = a.clone();
    for (local, bufs) in b.vars {
        out.vars.entry(local).or_default().extend(bufs);
    }
    for (id, bb) in b.buffers {
        let Some(ab) = a.buffers.get(&id) else {
            out.buffers.insert(id, bb);
            continue;
        };
        let ob = out.buffers.get_mut(&id).expect("copied from `a`");
        ob.written |= bb.written;
        for (node, &may) in &bb.producers {
            ob.producers
                .entry(*node)
                .and_modify(|m| *m |= may)
                .or_insert(true);
        }
        for (node, m) in ob.producers.iter_mut() {
            if !bb.producers.contains_key(node) {
                *m = true;
            }
        }
        ob.origin = match (ab.origin, bb.origin) {
            (Some((o, x)), Some((_, y))) => Some((o, x || y)),
            (Some((o, _)), None) | (None, Some((o, _))) => Some((o, true)),
            (None, None) => None,
        };
    }
    out
}

/// A short name of an expression kind, for the reason that the graph gives.
fn expression_kind(e: &Expr) -> &'static str {
    match e {
        Expr::MethodCall(_) => "a method call",
        Expr::IndexAccess(_) => "an element access",
        Expr::BinaryOp(_) | Expr::UnaryOp(_) | Expr::RelationalOp(_) | Expr::LogicalOp(_) => {
            "an operator"
        }
        Expr::MemberAccess(_) | Expr::StructInit(_) => "a struct field",
        Expr::EnumVariant(_) => "an enum value",
        Expr::Array(_) | Expr::VecMacro(_) => "an array",
        Expr::Closure(_) => "a closure",
        Expr::TaskBlock(_) | Expr::UnsafeBlock(_) => "a `tasks` block",
        Expr::IndirectCall(_) => "an indirect call",
        Expr::InlineMlir(_) => "inline MLIR",
        Expr::MacroCall(_) => "a macro call",
        Expr::Dereference(_) => "a pointer",
        Expr::Print(_) | Expr::Println(_) => "a print",
        _ => "an expression that the graph does not follow",
    }
}
