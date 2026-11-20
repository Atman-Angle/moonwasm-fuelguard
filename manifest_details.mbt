///|
pub const BUILTIN_CODEGEN_VERSION = "inline-per-instruction-v1"

///|
pub const SHARED_CODEGEN_VERSION = "p1-helper-v1"

///|
pub const HYBRID_CODEGEN_VERSION = "p2-hybrid-loop-inline-sites21-v1"

///|
pub const PREFIX_CODEGEN_VERSION = "p2-prefix-exact-v1"

///|
pub const JOIN_CODEGEN_VERSION = "join-span-debit-first-v1"

///|
pub const CACHED_JOIN_CODEGEN_VERSION = "join-span-packed-cache-v1"

///|
pub const COMPACT_JOIN_CODEGEN_VERSION = "join-span-compact-v1"

///|
pub const COMPACT_JOIN_V2_CODEGEN_VERSION = "join-span-compact-v2"

///|
pub const GROWTH_MODEL_VERSION = "growth-v1"

///|
fn[T : ToJson] manifest_optional(value : T?) -> Json {
  match value {
    Some(item) => Json(item)
    None => Json::null()
  }
}

///|
fn entry_site(sites : StackSites?, function_index : Int32) -> Json? {
  guard sites is Some(plan) && plan.entries[function_index] != 0 else {
    return None
  }
  Some({
    "id": Json(plan.entries[function_index]),
    "function_index": Json(function_index),
    "kind": "entry",
  })
}

///|
fn site_map_and_opcodes(
  semantic : SemanticPlan,
  fuel : Array[FuelFunctionPlan],
  stack : StackSites?,
) -> (Array[Json], Array[String]) {
  let locations : Array[Json] = []
  let keys : Map[String, Unit] = Map([])
  for index in 0..<semantic.module_index.imported_function_count {
    if entry_site(stack, index) is Some(entry) {
      locations.push(entry)
    }
  }
  for i, facts in semantic.functions {
    let function_index = facts.function_index
    if entry_site(stack, function_index) is Some(entry) {
      locations.push(entry)
    }
    // The per-function start includes any preceding Stack entry sites.
    let mut id = fuel[i].site_start
    for instruction in facts.instructions {
      keys[instruction.key] = ()
      if instruction.static_cost > 0L {
        id += 1
        locations.push({
          "id": Json(id),
          "function_index": Json(function_index),
          "kind": "instruction",
          "first_ordinal": Json(instruction.ordinal),
          "last_ordinal": Json(instruction.ordinal),
          "opcode": Json(instruction.key),
        })
      }
    }
  }
  let opcodes = keys.keys().collect()
  opcodes.sort()
  (locations, opcodes)
}

///|
fn appended_range(first_index : Int32, count : Int32) -> Json {
  { "first_index": Json(first_index), "count": Json(count) }
}

///|
fn appended_items(semantic : SemanticPlan, output : @lib.Module) -> Json {
  let index = semantic.module_index
  let @lib.GlobalSec(globals) = output.global_sec.unwrap()
  let @lib.CodeSec(bodies) = output.code_sec.unwrap_or(@lib.CodeSec::new([]))
  let locals = semantic.functions.mapi(fn(i, facts) {
    let @lib.Func(after, _) = bodies[i]
    {
      "function_index": Json(facts.function_index),
      "first_index": Json(facts.parameter_count + facts.local_count),
      "count": Json(after.length() - facts.local_count),
    }
  })
  {
    "types": appended_range(
      index.type_count,
      type_count(output) - index.type_count,
    ),
    "functions": appended_range(
      index.function_count(),
      bodies.length() - index.defined_function_count,
    ),
    "globals": appended_range(
      index.imported_global_count + index.defined_global_count,
      globals.length() - index.defined_global_count,
    ),
    "locals": Json(locals),
    "exports": [Json(trap_export_name), Json(trap_site_export_name)],
    "custom_sections": [Json(instrument_marker)],
  }
}

///|
fn manifest_value_type(ty : @lib.ValType) -> String {
  match ty {
    @lib.NumTypeValType(@lib.I32NumType) => "i32"
    @lib.NumTypeValType(@lib.I64NumType) => "i64"
    @lib.NumTypeValType(@lib.F32NumType) => "f32"
    @lib.NumTypeValType(@lib.F64NumType) => "f64"
    @lib.VecTypeValType => "v128"
    _ if ty == @lib.ValType::externref() => "externref"
    _ if ty == @lib.ValType::funcref() => "funcref"
    _ => @lib.PrettyPrint::pretty_print(ty, @lib.PrettyPrintContext::new())
  }
}

///|
fn manifest_table_type(table : @lib.TableType) -> Json {
  let @lib.TableType(element, limits) = table
  let fixed_size = match limits {
    @lib.I32Limits(min, Some(max)) => min == max
    @lib.I64Limits(min, Some(max)) => min == max
    _ => false
  }
  {
    "element_type": Json(manifest_value_type(@lib.ValType::ref_type(element))),
    "fixed_size": Json(fixed_size),
  }
}

///|
fn source_features(
  source : @lib.Module,
  index : ModuleIndex,
  opcodes : Array[String],
) -> Json {
  let value_types : Map[String, Unit] = Map([])
  let tables : Array[Json] = []
  let mut multi_value = false
  if source.type_sec is Some(@lib.TypeSec(entries)) {
    for entry in entries {
      let subtypes = match entry {
        @lib.SingleRecType(ty) => [ty]
        @lib.GroupRecType(types) => types
      }
      for subtype in subtypes {
        if subtype.get_comptype() is @lib.FuncCompType(params, results) {
          multi_value = multi_value || results.length() > 1
          for value in params {
            value_types[manifest_value_type(value)] = ()
          }
          for value in results {
            value_types[manifest_value_type(value)] = ()
          }
        }
      }
    }
  }
  if source.code_sec is Some(@lib.CodeSec(bodies)) {
    for @lib.Func(locals, _) in bodies {
      for run in locals.runs() {
        value_types[manifest_value_type(run.val_type())] = ()
      }
    }
  }
  if source.import_sec is Some(@lib.ImportSec(imports)) {
    for @lib.Import(_, _, kind) in imports {
      match kind {
        @lib.GlobalExternType(@lib.GlobalType(value, _)) =>
          value_types[manifest_value_type(value)] = ()
        @lib.TableExternType(table) => tables.push(manifest_table_type(table))
        _ => ()
      }
    }
  }
  if source.global_sec is Some(@lib.GlobalSec(globals)) {
    for @lib.Global(@lib.GlobalType(value, _), _) in globals {
      value_types[manifest_value_type(value)] = ()
    }
  }
  if source.table_sec is Some(@lib.TableSec(entries)) {
    for @lib.Table(table, _) in entries {
      tables.push(manifest_table_type(table))
    }
  }
  let declared_value_types = value_types.keys().collect()
  declared_value_types.sort()
  {
    "memory_count": Json(index.memory_count),
    "table_count": Json(index.table_count),
    "tables": Json(tables),
    "has_start": Json(index.start_function_index is Some(_)),
    "has_multi_value_signature": Json(multi_value),
    "declared_value_types": Json(declared_value_types),
    "function_body_opcodes": Json(opcodes),
  }
}

///|
fn builtin_manifest_details(
  config : InstrumentConfig,
  semantic : SemanticPlan,
  source : @lib.Module,
  output : @lib.Module,
  fuel : Array[FuelFunctionPlan],
  stack : StackSites?,
  profile : String,
) -> Json {
  let (sites, opcodes) = site_map_and_opcodes(semantic, fuel, stack)
  let guards = config.guard_config()
  let imports = guards.allowed_imports()
  imports.sort()
  let allowed_imports : Array[Json] = []
  for i, name in imports {
    if i == 0 || imports[i - 1] != name {
      let parts = name.split(".").collect()
      allowed_imports.push({
        "module": Json(parts[0].to_owned()),
        "name": Json(parts[1].to_owned()),
      })
    }
  }
  let limits = config.stack_config()
  let details : Map[String, Json] = {
    "profile": Json(profile),
    "fuel_model": Json(config.codegen().fuel_model()),
    "stack_model": manifest_optional(
      if config.profile() is Legacy {
        None
      } else {
        Some(stack_model_version)
      },
    ),
    "growth_model": Json(GROWTH_MODEL_VERSION),
    "diagnostics_abi": Json(diagnostics_abi_version),
    "codegen": Json(config.codegen().version()),
    "config": {
      "fuel": Json(config.fuel().budget()),
      "max_stack_units": manifest_optional(
        limits.map(fn(value) { value.max_units }),
      ),
      "max_call_depth": manifest_optional(
        limits.map(fn(value) { value.max_depth }),
      ),
      "max_memory_pages": manifest_optional(guards.max_memory_pages()),
      "max_table_elements": manifest_optional(guards.max_table_elements()),
      "allowed_imports": Json(allowed_imports),
    },
    "features": source_features(source, semantic.module_index, opcodes),
    "appended": appended_items(semantic, output),
    "sites": Json(sites),
  }
  if config.codegen().uses_join_spans() {
    let spans : Array[Json] = []
    for function in fuel {
      for offset, span in function.join_spans {
        if span is Some(span) {
          spans.push({
            "first_site": Json(function.site_start + offset + 1),
            "length": Json(span.count),
          })
        }
      }
    }
    details["fuel_spans"] = Json(spans)
  }
  Json::object(details)
}
