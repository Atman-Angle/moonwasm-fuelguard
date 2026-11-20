///|
fn same_global_initializer(before : @lib.Expr, after : @lib.Expr) -> Bool {
  let @lib.Expr(before) = before
  let @lib.Expr(after) = after
  if before.length() != after.length() {
    return false
  }
  for i, item in before {
    // Numeric equality collapses signed zeros and rejects identical NaNs.
    let same = match (item, after[i]) {
      (@lib.F32Const(@lib.F32(a)), @lib.F32Const(@lib.F32(b))) =>
        a.reinterpret_as_uint() == b.reinterpret_as_uint()
      (@lib.F64Const(@lib.F64(a)), @lib.F64Const(@lib.F64(b))) =>
        a.reinterpret_as_uint64() == b.reinterpret_as_uint64()
      (a, b) => a == b
    }
    if !same {
      return false
    }
  }
  true
}

///|
fn audit_pipeline(
  source : @lib.Module,
  fuel : FuelState,
  output : @lib.Module,
  fuel_plan : Array[FuelFunctionPlan],
  growth : GrowthPlan,
  stack : StackPlan?,
) -> Result[Unit, InstrumentError] {
  if source.import_sec != output.import_sec {
    return Err(PipelineAuditFailed("import list changed"))
  }
  if source.mem_sec != output.mem_sec ||
    source.table_sec != output.table_sec ||
    source.data_sec != output.data_sec ||
    source.data_cnt_sec != output.data_cnt_sec ||
    source.tag_sec != output.tag_sec {
    return Err(
      PipelineAuditFailed("memory, table, data or tag declarations changed"),
    )
  }
  if source.custom_secs != output.custom_secs ||
    source.name_sec != output.name_sec ||
    source.raw_name_sec_payload != output.raw_name_sec_payload {
    return Err(PipelineAuditFailed("source custom sections changed"))
  }
  let before_globals = match source.global_sec {
    Some(@lib.GlobalSec(entries)) => entries
    None => []
  }
  guard output.global_sec is Some(@lib.GlobalSec(globals)) else {
    return Err(PipelineAuditFailed("diagnostic globals are missing"))
  }
  let generated_globals = if stack is Some(_) { 5 } else { 3 }
  if globals.length() != before_globals.length() + generated_globals {
    return Err(
      PipelineAuditFailed("original or generated global indexes changed"),
    )
  }
  for i, original in before_globals {
    let @lib.Global(original_type, original_init) = original
    let @lib.Global(actual_type, actual_init) = globals[i]
    if original_type != actual_type ||
      !same_global_initializer(original_init, actual_init) {
      return Err(PipelineAuditFailed("original global at index \{i} changed"))
    }
  }
  let base = imported_global_count(source) + before_globals.length()
  let entries = match source.export_sec {
    Some(@lib.ExportSec(exports)) => exports.copy()
    None => []
  }
  for i, name in [trap_export_name, trap_site_export_name] {
    entries.push(
      @lib.Export::new(
        @lib.Name::from_string(name),
        @lib.ExternIdx::global(stack_global(base + i + 1)),
      ),
    )
    let @lib.Global(ty, value) = globals[before_globals.length() + i + 1]
    if ty != @lib.GlobalType::new(@lib.ValType::i32(), true) ||
      value != @lib.Expr::new([stack_const(0)]) {
      return Err(
        PipelineAuditFailed("diagnostic global differs from the versioned ABI"),
      )
    }
  }
  let source_exports = source.with_export_sec(@lib.ExportSec::new(entries))
  let expected = match stack {
    Some(plan) =>
      rewrite_stack_references(source_exports, plan.external, plan.indirect) catch {
        StackError(reason) => return Err(PipelineAuditFailed(reason))
      }
    None => source_exports
  }
  if output.export_sec != expected.export_sec ||
    output.start_sec != expected.start_sec ||
    output.elem_sec != expected.elem_sec {
    return Err(
      PipelineAuditFailed(
        "export, start or element reference differs from the plan",
      ),
    )
  }
  audit_function_indexes(source, fuel, output, fuel_plan, growth, stack)
}

///|
fn audit_function_indexes(
  source : @lib.Module,
  fuel : FuelState,
  output : @lib.Module,
  fuel_plan : Array[FuelFunctionPlan],
  growth : GrowthPlan,
  stack : StackPlan?,
) -> Result[Unit, InstrumentError] {
  let expected_types = match source.type_sec {
    Some(@lib.TypeSec(entries)) => entries.copy()
    None => []
  }
  let expected_signatures = match source.func_sec {
    Some(@lib.FuncSec(entries)) => entries.copy()
    None => []
  }
  let original_defined = expected_signatures.length()
  let fuel_helper = match (fuel.join_failure, fuel.prefix_failure) {
    (Some(_) as failure, _) | (_, Some(_) as failure) => failure
    _ => fuel.charge_helper
  }
  if fuel_helper is Some(helper) {
    let expected = imported_functions(source) + original_defined
    if func_number(helper) != expected {
      return Err(PipelineAuditFailed("wrong charge helper index"))
    }
    let (signature, definition) = charge_helper_definition(fuel)
    let body = match output.code_sec {
      Some(@lib.CodeSec(bodies)) => bodies.get(original_defined)
      None => None
    }
    if body != Some(definition) {
      return Err(
        PipelineAuditFailed("charge helper body differs from the plan"),
      )
    }
    expected_signatures.push(
      @lib.TypeIdx::new(expected_types.length().reinterpret_as_uint()),
    )
    expected_types.push(signature)
  }
  if fuel.join_shared is Some(helper) {
    let expected = imported_functions(source) + original_defined + 1
    if func_number(helper) != expected || fuel.join_failure is None {
      return Err(PipelineAuditFailed("wrong shared span helper index"))
    }
    let (signature, definition) = join_shared_definition(fuel)
    let body = match output.code_sec {
      Some(@lib.CodeSec(bodies)) => bodies.get(original_defined + 1)
      None => None
    }
    if body != Some(definition) {
      return Err(
        PipelineAuditFailed("shared span helper body differs from the plan"),
      )
    }
    expected_signatures.push(
      @lib.TypeIdx::new(expected_types.length().reinterpret_as_uint()),
    )
    expected_types.push(signature)
  }
  for entry in [growth.memory, growth.table] {
    if entry is Some(helper) {
      let (signature, _) = helper.generate(fuel)
      expected_signatures.push(
        @lib.TypeIdx::new(expected_types.length().reinterpret_as_uint()),
      )
      expected_types.push(signature)
    }
  }
  let first_wrapper = expected_signatures.length()
  let output_functions = match output.code_sec {
    Some(@lib.CodeSec(bodies)) => bodies
    None => []
  }
  if stack is Some(plan) {
    expected_types.append(plan.types)
    for i, wrapper in plan.wrappers {
      expected_signatures.push(wrapper.type_index)
      let index = first_wrapper + i
      guard index < output_functions.length() else {
        return Err(PipelineAuditFailed("missing planned wrapper"))
      }
      let @lib.Func(_, @lib.Expr(body)) = output_functions[index]
      let calls = body.filter(fn(instruction) { instruction is @lib.Call(_) })
      if calls != [@lib.Instruction::call(func_index(wrapper.target))] {
        return Err(
          PipelineAuditFailed(
            "wrapper does not call its planned original target",
          ),
        )
      }
    }
  }
  let actual_types = match output.type_sec {
    Some(@lib.TypeSec(entries)) => entries
    None => []
  }
  let actual_signatures = match output.func_sec {
    Some(@lib.FuncSec(entries)) => entries
    None => []
  }
  if expected_types != actual_types || expected_signatures != actual_signatures {
    return Err(
      PipelineAuditFailed("function or type indexes differ from the plan"),
    )
  }
  let source_functions = match source.code_sec {
    Some(@lib.CodeSec(bodies)) => bodies
    None => []
  }
  for i in 0..<original_defined {
    let @lib.Func(before, _) = source_functions[i]
    let @lib.Func(after, _) = output_functions[i]
    let expected = before.copy()
    for ty in fuel_plan[i].appended_locals {
      expected.push(ty)
    }
    if stack is Some(plan) && plan.indirect_locals[i] is Some(_) {
      expected.push(@lib.ValType::i32())
    }
    if expected != after {
      return Err(
        PipelineAuditFailed(
          "original or generated local indexes differ from the plan",
        ),
      )
    }
  }
  Ok(())
}
