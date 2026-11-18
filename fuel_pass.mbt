/// FuelGuard static metering templates.

///|
fn fuel_charge_instructions(
  fuel_global : @lib.GlobalIdx,
  temp_local : @lib.LocalIdx,
  trap_global : @lib.GlobalIdx,
  trap_site_global : @lib.GlobalIdx,
  cost : @lib.Instruction,
  site : @lib.Instruction,
) -> Array[@lib.Instruction] {
  [
    @lib.Instruction::global_get(fuel_global),
    @lib.Instruction::local_tee(temp_local),
    cost,
    @lib.Instruction::i64_lt_s(),
    @lib.Instruction::if_(
      @lib.BlockType::void_(),
      charge_trap(trap_global, trap_site_global, TrapCode::Fuel, site),
      None,
    ),
    @lib.Instruction::local_get(temp_local),
    cost,
    @lib.Instruction::i64_sub(),
    @lib.Instruction::global_set(fuel_global),
  ]
}

///|
fn append_charge(
  out : Array[@lib.Instruction],
  state : FuelState,
  temp_local : @lib.LocalIdx,
  cost : Int64,
  site : Int32,
) -> Unit {
  let cost = @lib.Instruction::i64_const(@lib.I64::new(cost))
  let site = @lib.Instruction::i32_const(@lib.I32::new(site))
  match state.charge_helper {
    Some(helper) => out.append([cost, site, @lib.Instruction::call(helper)])
    None =>
      out.append(
        fuel_charge_instructions(
          state.fuel_global,
          temp_local,
          state.trap_global,
          state.trap_site_global,
          cost,
          site,
        ),
      )
  }
}

///|
fn charge_helper_definition(state : FuelState) -> (@lib.RecType, @lib.Func) {
  if state.prefix_failure is Some(_) {
    return prefix_failure_definition(state)
  }
  let signature = @lib.CompType::func(
    [@lib.ValType::i64(), @lib.ValType::i32()],
    [],
  )
  let body = fuel_charge_instructions(
    state.fuel_global,
    @lib.LocalIdx::new(2U),
    state.trap_global,
    state.trap_site_global,
    @lib.Instruction::local_get(@lib.LocalIdx::new(0U)),
    @lib.Instruction::local_get(@lib.LocalIdx::new(1U)),
  )
  (
    @lib.RecType::new(@lib.SubType::comp_type(signature)),
    @lib.Func::new(
      @lib.Locals::from_types([@lib.ValType::i64()]),
      @lib.Expr::new(body),
    ),
  )
}

///|
fn rewrite_expr(
  body : @lib.Expr,
  state : FuelState,
  temp_local : @lib.LocalIdx,
  site_id : Ref[Int32],
  dynamic_locals : DynamicLocals?,
) -> Result[@lib.Expr, InstrumentError] {
  let @lib.Expr(instructions) = body
  let out : Array[@lib.Instruction] = []
  let mut covered_until = 0
  for index, instruction in instructions {
    let key = instruction_key(instruction)
    guard fuel_v1_rule(key) is Some(rule) else {
      return Err(UnsupportedFeature("opcode outside fuel-v1 pricing allowlist"))
    }
    let cost = rule.base
    if cost > 0L {
      site_id.val += 1
      if state.prefix_failure is Some(helper) {
        if index >= covered_until {
          let (end, prefix, total) = prefix_charge_span(
            instructions, index, rule,
          )
          append_prefix_charge(
            out,
            state,
            helper,
            temp_local,
            site_id.val,
            prefix,
            total,
          )
          covered_until = end
        }
      } else {
        append_charge(out, state, temp_local, cost, site_id.val)
      }
    }
    // Fuel charges the source grow site. Growth lowers it in the next pass.
    if instruction is @lib.MemoryGrow(_) || instruction is @lib.TableGrow(_) {
      out.push(instruction)
      continue
    }
    let rewritten : @lib.Instruction = match instruction {
      @lib.Block(block_type, child) =>
        @lib.Instruction::block(
          block_type,
          match
            rewrite_expr(child, state, temp_local, site_id, dynamic_locals) {
            Ok(value) => value
            Err(error) => return Err(error)
          },
        )
      @lib.Loop(block_type, child) =>
        @lib.Instruction::loop_(
          block_type,
          match
            rewrite_expr(child, state, temp_local, site_id, dynamic_locals) {
            Ok(value) => value
            Err(error) => return Err(error)
          },
        )
      @lib.If(block_type, then_body, else_body) => {
        let then_out = match
          rewrite_expr(
            @lib.Expr::new(then_body),
            state,
            temp_local,
            site_id,
            dynamic_locals,
          ) {
          Ok(@lib.Expr(value)) => value
          Err(error) => return Err(error)
        }
        let else_out = match else_body {
          Some(value) =>
            match
              rewrite_expr(
                @lib.Expr::new(value),
                state,
                temp_local,
                site_id,
                dynamic_locals,
              ) {
              Ok(@lib.Expr(result)) => Some(result)
              Err(error) => return Err(error)
            }
          None => None
        }
        @lib.Instruction::if_(block_type, then_out, else_out)
      }
      @lib.Try(block_type, child, catches, delegate) => {
        let body_out = match
          rewrite_expr(child, state, temp_local, site_id, dynamic_locals) {
          Ok(value) => value
          Err(error) => return Err(error)
        }
        let catches_out : Array[@lib.LegacyCatch] = []
        for item in catches {
          match item {
            @lib.LegacyCatch(tag, catch_body) => {
              let value = match
                rewrite_expr(
                  catch_body, state, temp_local, site_id, dynamic_locals,
                ) {
                Ok(value) => value
                Err(error) => return Err(error)
              }
              catches_out.push(@lib.LegacyCatch::tagged(tag, value))
            }
            @lib.LegacyCatchAll(catch_body) => {
              let value = match
                rewrite_expr(
                  catch_body, state, temp_local, site_id, dynamic_locals,
                ) {
                Ok(value) => value
                Err(error) => return Err(error)
              }
              catches_out.push(@lib.LegacyCatch::all(value))
            }
          }
        }
        @lib.Instruction::try_(block_type, body_out, catches_out, delegate~)
      }
      @lib.TryTable(block_type, catches, child) =>
        @lib.Instruction::try_table(
          block_type,
          catches,
          match
            rewrite_expr(child, state, temp_local, site_id, dynamic_locals) {
            Ok(value) => value
            Err(error) => return Err(error)
          },
        )
      _ => instruction
    }
    if rule.per_unit > 0L {
      guard dynamic_locals is Some(locals) && dynamic_key_is_supported(key) else {
        return Err(UnsupportedFeature("S07 dynamic locals unavailable"))
      }
      append_dynamic_operation(
        out,
        instruction,
        locals,
        state,
        temp_local,
        rule,
        site_id.val,
      )
    } else {
      out.push(rewritten)
    }
  }
  Ok(@lib.Expr::new(out))
}

///|
priv struct FuelFunctionPlan {
  scratch_index : Int32
  appended_locals : Array[@lib.ValType]
  dynamic_locals : DynamicLocals?
  site_start : Int32
  site_end : Int32
  shared_charge : Bool
}

///|
// Frozen from the lower median of charged sites in loop-free tuning
// application functions. See docs/evidence/S20.md for provenance.
const HYBRID_MIN_SITES : Int32 = 21

///|
fn plan_fuel(
  semantic : SemanticPlan,
  stack_sites : StackSites?,
  codegen~ : CodegenLayout = P0,
) -> Array[FuelFunctionPlan] {
  let mut next_site = 0
  let functions = []
  for facts in semantic.functions {
    let site_start = match stack_sites {
      Some(plan) => plan.starts[facts.function_index]
      None => next_site
    }
    next_site = site_start
    for instruction in facts.instructions {
      if instruction.static_cost > 0L {
        next_site += 1
      }
    }
    let scratch_index = facts.parameter_count + facts.local_count
    let shared_charge = match codegen {
      P0 | P2Prefix => false
      P1 => true
      P2 => facts.loop_count == 0 && next_site - site_start >= HYBRID_MIN_SITES
    }
    let appended_locals = if shared_charge { [] } else { [@lib.ValType::i64()] }
    let dynamic_index = scratch_index + appended_locals.length()
    let dynamic_locals = if facts.instructions.any(fn(item) {
        dynamic_key_is_supported(item.key)
      }) {
      appended_locals.push(@lib.ValType::i32())
      appended_locals.push(@lib.ValType::i64())
      Some({
        length: @lib.LocalIdx::new(dynamic_index.reinterpret_as_uint()),
        widened_length: @lib.LocalIdx::new(
          (dynamic_index + 1).reinterpret_as_uint(),
        ),
      })
    } else {
      None
    }
    functions.push({
      scratch_index,
      appended_locals,
      dynamic_locals,
      site_start,
      site_end: next_site,
      shared_charge,
    })
  }
  functions
}

///|
fn emit_fuel(
  config : FuelConfig,
  wasm_module : @lib.Module,
  plan : Array[FuelFunctionPlan],
  site_count : Int32,
  charge_helper~ : @lib.FuncIdx? = None,
  codegen~ : CodegenLayout = P0,
  stage~ : (String) -> Unit = fn(_) { () },
) -> Result[(FuelState, String), InstrumentError] {
  let state = match add_fuel_state(wasm_module, config.budget(), stage~) {
    Ok(value) => value
    Err(error) => return Err(error)
  }
  let state = if codegen is P2Prefix {
    { ..state, prefix_failure: charge_helper, }
  } else {
    { ..state, charge_helper, }
  }
  stage("fuel_rewrite")
  let functions = match wasm_module.code_sec {
    Some(@lib.CodeSec(values)) => values
    None => []
  }
  let rewritten : Array[@lib.Func] = []
  for index, function in functions {
    let function_plan = plan[index]
    let function_state = if function_plan.shared_charge {
      state
    } else {
      { ..state, charge_helper: None, }
    }
    let site_id = Ref(function_plan.site_start)
    let @lib.Func(locals, body) = function
    let new_locals = locals.copy()
    for ty in function_plan.appended_locals {
      new_locals.push(ty)
    }
    let new_body = match
      rewrite_expr(
        body,
        function_state,
        @lib.LocalIdx::new(function_plan.scratch_index.reinterpret_as_uint()),
        site_id,
        function_plan.dynamic_locals,
      ) {
      Ok(value) => value
      Err(error) => return Err(error)
    }
    if site_id.val != function_plan.site_end {
      return Err(
        PipelineAuditFailed("FuelPass site count diverged from the source plan"),
      )
    }
    rewritten.push(@lib.Func::new(new_locals, new_body))
  }
  let output = if wasm_module.code_sec is Some(_) {
    state.wasm_module.with_code_sec(@lib.CodeSec::new(rewritten))
  } else {
    state.wasm_module
  }
  let output = if charge_helper is Some(_) {
    let types = match wasm_module.type_sec {
      Some(@lib.TypeSec(entries)) => entries.copy()
      None => []
    }
    let signatures = match wasm_module.func_sec {
      Some(@lib.FuncSec(entries)) => entries.copy()
      None => []
    }
    let (signature, definition) = charge_helper_definition(state)
    signatures.push(@lib.TypeIdx::new(types.length().reinterpret_as_uint()))
    types.push(signature)
    rewritten.push(definition)
    output
    .with_type_sec(@lib.TypeSec::new(types))
    .with_func_sec(@lib.FuncSec::new(signatures))
    .with_code_sec(@lib.CodeSec::new(rewritten))
  } else {
    output
  }
  stage("validate_fuel")
  match validate_wasm(output, "FuelPass") {
    Ok(_) => {
      let mode = if codegen is P2Prefix {
        "P2-prefix-i64"
      } else if codegen is P2 {
        "P2-i64"
      } else if charge_helper is Some(_) {
        "P1-i64"
      } else {
        "P0-i64"
      }
      let note = "fuel: version=\{fuel_v1_version} mode=\{mode} budget=\{config.budget()} functions=\{defined_function_count(wasm_module)} sites=\{site_count} loops=\{count_loops(wasm_module)}"
      Ok(({ ..state, wasm_module: output, }, note))
    }
    Err(error) => Err(error)
  }
}
