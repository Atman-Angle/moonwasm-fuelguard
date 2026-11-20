///|
fn valid_sha256(text : String) -> Bool {
  if text.length() != 64 {
    return false
  }
  for char in text {
    if !(char >= '0' && char <= '9') && !(char >= 'a' && char <= 'f') {
      return false
    }
  }
  true
}

///|
priv struct ArtifactJoinSpan {
  first : Int32
  length : Int32
  function_index : Int32
}

///|
priv suberror JoinGuardError {
  MalformedJoinGuard
}

///|
fn valid_join_spans(
  spans : Array[Json],
  sites : Array[Json],
  guards : Array[ArtifactJoinSpan],
) -> Bool {
  if spans.length() != guards.length() {
    return false
  }
  let instructions = []
  for site in sites {
    guard site is Json::Object(row) &&
      row.get("id") is Some(Json::Number(_, ..)) &&
      row.get("function_index") is Some(Json::Number(_, ..)) else {
      return false
    }
    match row.get("kind") {
      Some(Json::String("instruction")) => instructions.push(row)
      Some(Json::String("entry")) => ()
      _ => return false
    }
  }
  let mut cursor = 0
  for index, span in spans {
    let actual = guards[index]
    guard span is Json::Object(row) &&
      row.get("first_site") == Some(Json(actual.first)) &&
      row.get("length") == Some(Json(actual.length)) &&
      actual.length > 0 &&
      actual.length <= instructions.length() - cursor else {
      return false
    }
    let function = Some(Json(actual.function_index))
    for i in 0..<actual.length {
      let instruction = instructions[cursor + i]
      guard instruction.get("id") == Some(Json(actual.first + i)) &&
        instruction.get("function_index") == function else {
        return false
      }
    }
    cursor += actual.length
  }
  cursor == instructions.length()
}

///|
// Anchor the replay helper to the private globals of this artifact, not to
// a function index supplied by the sidecar.
fn join_replay_index(
  exports : Array[@lib.Export],
  functions : Array[@lib.Func],
  imported : Int32,
) -> @lib.FuncIdx? {
  let name = @lib.Name::from_string(@core.trap_export_name)
  let mut diagnostic = None
  for @lib.Export(key, target) in exports {
    if key == name && target is @lib.GlobalExternIdx(@lib.GlobalIdx(index)) {
      diagnostic = Some(index)
    }
  }
  guard diagnostic is Some(index) && index > 0U else { return None }
  let tail = [
    @lib.Instruction::local_get(@lib.LocalIdx::new(1U)),
    @lib.Instruction::global_set(@lib.GlobalIdx::new(index - 1U)),
    @lib.Instruction::i32_const(@lib.I32::new(1)),
    @lib.Instruction::global_set(@lib.GlobalIdx::new(index)),
    @lib.Instruction::local_get(@lib.LocalIdx::new(0U)),
    @lib.Instruction::global_set(@lib.GlobalIdx::new(index + 1U)),
    @lib.Instruction::unreachable_(),
  ]
  for i, @lib.Func(_, @lib.Expr(body)) in functions {
    if body.length() > tail.length() &&
      body[body.length() - tail.length():] == tail[:] {
      return Some(@lib.FuncIdx::new((imported + i).reinterpret_as_uint()))
    }
  }
  None
}

///|
fn artifact_join_spans(
  body : Array[@lib.Instruction],
  helper : @lib.FuncIdx,
  function_index : Int32,
  rows : Array[ArtifactJoinSpan],
  compact : Bool,
  shared : @lib.FuncIdx?,
) -> Unit raise JoinGuardError {
  for index, instruction in body {
    match instruction {
      @lib.Block(_, @lib.Expr(child)) | @lib.Loop(_, @lib.Expr(child)) =>
        artifact_join_spans(
          child, helper, function_index, rows, compact, shared,
        )
      @lib.If(_, yes, no) =>
        if no is None &&
          yes[:]
          is [
            @lib.I32Const(@lib.I32(site)),
            @lib.LocalGet(_)
            | @lib.GlobalGet(_),
            @lib.I64Const(@lib.I64(profile)),
            @lib.Call(target),
          ] &&
          target == helper {
          rows.push({
            first: site,
            length: join_profile_length(profile, compact),
            function_index,
          })
        } else {
          artifact_join_spans(
            yes, helper, function_index, rows, compact, shared,
          )
          if no is Some(other) {
            artifact_join_spans(
              other, helper, function_index, rows, compact, shared,
            )
          }
        }
      @lib.Call(target) if shared == Some(target) => {
        guard index >= 2 &&
          body[index - 2] is @lib.I32Const(@lib.I32(site)) &&
          body[index - 1] is @lib.I64Const(@lib.I64(profile)) else {
          raise MalformedJoinGuard
        }
        rows.push({
          first: site,
          length: join_profile_length(profile, true),
          function_index,
        })
      }
      @lib.Call(target) if compact && target == helper =>
        raise MalformedJoinGuard
      _ => ()
    }
  }
}

///|
fn join_profile_length(
  profile : Int64,
  compact : Bool,
) -> Int32 raise JoinGuardError {
  if compact {
    let mut weights = (profile >> 7) & ((1L << 57) - 1L)
    let mut total = 0L
    let mut count = 0
    while weights != 0L {
      let weight = weights & 7L
      if weight == 0L || weight == 7L {
        raise MalformedJoinGuard
      }
      total += if weight == 6L { 8L } else { weight }
      count += 1
      weights = weights >> 3
    }
    if count == 0 || total != (profile & 127L) || total > 95L {
      raise MalformedJoinGuard
    }
    return count
  }
  let mut count = 0
  while count < @core.JOIN_SPAN_LIMIT && ((profile >> (3 * count)) & 7L) != 0L {
    count += 1
  }
  count
}

///|
fn shared_join_index(
  functions : Array[@lib.Func],
  imported : Int32,
  replay : @lib.FuncIdx,
) -> @lib.FuncIdx? {
  let @lib.FuncIdx(index) = replay
  let next = index.reinterpret_as_int() + 1
  guard functions.get(next - imported) is Some(@lib.Func(_, @lib.Expr(body))) &&
    body[:]
    is [
      @lib.GlobalGet(read),
      ..,
      @lib.If(_, yes, None),
      @lib.LocalGet(@lib.LocalIdx(2U)),
      @lib.GlobalSet(write),
    ] &&
    read == write &&
    yes[:]
    is [
      @lib.LocalGet(@lib.LocalIdx(0U)),
      @lib.LocalGet(@lib.LocalIdx(2U)),
      @lib.LocalGet(@lib.LocalIdx(1U)),
      @lib.Call(target),
    ] &&
    target == replay else {
    return None
  }
  Some(@lib.FuncIdx::new(next.reinterpret_as_uint()))
}

///|
fn verify_join_span_bytes(
  wasm : Bytes,
  details : Map[String, Json],
  codegen : @core.CodegenLayout,
) -> Result[Unit, String] {
  guard details.get("fuel_spans") is Some(Json::Array(spans)) &&
    details.get("sites") is Some(Json::Array(sites)) else {
    return Err("incomplete manifest")
  }
  let module_ = match @core.decode_wasm(wasm) {
    Ok(module_) => module_
    Err(error) => return Err(error.message())
  }
  let imported = match module_.import_sec {
    Some(@lib.ImportSec(imports)) =>
      imports
      .filter(fn(item) { item is @lib.Import(_, _, @lib.FuncExternType(_)) })
      .length()
    None => 0
  }
  let rows : Array[ArtifactJoinSpan] = []
  if module_.code_sec is Some(@lib.CodeSec(functions)) &&
    module_.export_sec is Some(@lib.ExportSec(exports)) &&
    join_replay_index(exports, functions, imported) is Some(helper) {
    let compact = codegen is (@core.JoinSpanCompact | @core.JoinSpanCompactV2)
    let shared = if compact {
      shared_join_index(functions, imported, helper)
    } else {
      None
    }
    let @lib.FuncIdx(replay) = helper
    for index, @lib.Func(_, @lib.Expr(body)) in functions {
      if compact && imported + index >= replay.reinterpret_as_int() {
        break
      }
      artifact_join_spans(body, helper, imported + index, rows, compact, shared) catch {
        MalformedJoinGuard =>
          return Err("malformed Wasm join-span metering guard")
      }
    }
  }
  if !valid_join_spans(spans, sites, rows) {
    return Err(
      "manifest fuel_spans or instruction sites do not match Wasm metering guards",
    )
  }
  Ok(())
}

///|
fn complete_instrumentation(
  details : Map[String, Json],
  passes : Array[Json],
  codegen : @core.CodegenLayout,
) -> Bool {
  let stages = [Json("FuelPass"), Json("GrowthPass")]
  let profile = match details.get("profile") {
    Some(Json::String("production-v1" as profile)) => {
      stages.push(Json("StackPass"))
      profile
    }
    Some(Json::String("fuel-growth-v1" | "legacy" as profile)) => profile
    _ => return false
  }
  if passes != stages {
    return false
  }
  let stack_model = match details.get("stack_model") {
    Some(Json::String(version)) =>
      profile != "legacy" && version == @core.stack_model_version
    Some(Json::Null) => profile == "legacy"
    _ => false
  }
  details.get("fuel_model") == Some(Json(codegen.fuel_model())) &&
  details.get("growth_model") == Some(Json(@core.GROWTH_MODEL_VERSION)) &&
  details.get("diagnostics_abi") == Some(Json(@core.diagnostics_abi_version)) &&
  (codegen is @core.P0 || profile == "production-v1") &&
  stack_model &&
  details.get("config") is Some(Json::Object(config)) &&
  config.get("fuel") is Some(Json::String(_)) &&
  config.get("allowed_imports") is Some(Json::Array(_)) &&
  config.get("max_stack_units") is Some(Json::String(_) | Json::Null) &&
  config.get("max_call_depth") is Some(Json::String(_) | Json::Null) &&
  config.get("max_memory_pages") is Some(Json::Number(_, ..) | Json::Null) &&
  config.get("max_table_elements") is Some(Json::Number(_, ..) | Json::Null) &&
  details.get("appended") is Some(Json::Object(appended)) &&
  appended.get("types") is Some(Json::Object(_)) &&
  appended.get("functions") is Some(Json::Object(_)) &&
  appended.get("globals") is Some(Json::Object(_)) &&
  appended.get("locals") is Some(Json::Array(_)) &&
  appended.get("exports") is Some(Json::Array(_)) &&
  appended.get("custom_sections") is Some(Json::Array(_)) &&
  details.get("features") is Some(Json::Object(features)) &&
  features.get("memory_count") is Some(Json::Number(_, ..)) &&
  features.get("table_count") is Some(Json::Number(_, ..)) &&
  features.get("tables") is Some(Json::Array(_)) &&
  features.get("has_start") is Some(Json::True | Json::False) &&
  features.get("has_multi_value_signature") is Some(Json::True | Json::False) &&
  features.get("declared_value_types") is Some(Json::Array(_)) &&
  features.get("function_body_opcodes") is Some(Json::Array(_)) &&
  details.get("sites") is Some(Json::Array(_))
}

///|
fn verify_delivery_manifest(
  wasm : Bytes,
  manifest : Bytes,
) -> Result[Unit, String] {
  let json = @json.parse(@utf8.decode(manifest), reject_duplicate_keys=true) catch {
    error => return Err("invalid manifest JSON: \{error}")
  }
  guard json is Json::Object(fields) &&
    fields.get("schema") == Some(Json(MANIFEST_SCHEMA)) else {
    return Err("missing or unsupported manifest schema")
  }
  guard fields.get("input_sha256") is Some(Json::String(input_hash)) &&
    valid_sha256(input_hash) &&
    fields.get("output_sha256") is Some(Json::String(output_hash)) &&
    valid_sha256(output_hash) &&
    fields.get("tool_version") is Some(Json::String(version)) &&
    version != "" &&
    fields.get("passes") is Some(Json::Array(passes)) &&
    fields.get("instrumentation") is Some(Json::Object(details)) else {
    return Err("incomplete manifest")
  }
  let codegen = match details.get("codegen") {
    Some(Json::String(version)) if version == @core.BUILTIN_CODEGEN_VERSION =>
      @core.P0
    Some(Json::String(version)) if version == @core.SHARED_CODEGEN_VERSION =>
      @core.P1
    Some(Json::String(version)) if version == @core.HYBRID_CODEGEN_VERSION =>
      @core.P2
    Some(Json::String(version)) if version == @core.PREFIX_CODEGEN_VERSION =>
      @core.P2Prefix
    Some(Json::String(version)) if version == @core.JOIN_CODEGEN_VERSION =>
      @core.JoinSpan
    Some(Json::String(version)) if version == @core.CACHED_JOIN_CODEGEN_VERSION =>
      @core.JoinSpanCached
    Some(Json::String(version)) if version == @core.COMPACT_JOIN_CODEGEN_VERSION =>
      @core.JoinSpanCompact
    Some(Json::String(version)) if version ==
      @core.COMPACT_JOIN_V2_CODEGEN_VERSION => @core.JoinSpanCompactV2
    _ => return Err("incomplete manifest")
  }
  if !complete_instrumentation(details, passes, codegen) {
    return Err("incomplete manifest")
  }
  if sha256_hex(wasm) != output_hash {
    return Err("Wasm SHA-256 does not match manifest output_sha256")
  }
  let profile = match details.get("profile") {
    Some(Json::String("production-v1")) => @core.ProductionV1
    Some(Json::String("fuel-growth-v1")) => @core.FuelGrowthV1
    _ => @core.Legacy
  }
  let checked = @core.verify_builtin_artifact(wasm, profile, codegen~).map_err(fn(
    error,
  ) {
    error.message()
  })
  if checked is Ok(_) && codegen.fuel_model() == @core.JOIN_FUEL_VERSION {
    verify_join_span_bytes(wasm, details, codegen)
  } else {
    checked
  }
}

///|
async fn read_delivery_file(path : String, input_limit? : Int64) -> Bytes {
  if @aio.kind(path) != @aio.Regular {
    raise DeliveryError("expected a regular file")
  }
  let file = @aio.open(path, mode=ReadOnly)
  defer file.close()
  let size = file.size()
  if input_limit is Some(limit) && size > limit {
    raise DeliveryError("module bytes \{size} exceeds input limit \{limit}")
  }
  if file.kind() != @aio.Regular || size < 0L || size > 2_147_483_647L {
    raise DeliveryError("expected a regular file of representable size")
  }
  let bytes = file.read_exactly_at(size.to_int(), position=0L)
  if file.size() != size {
    raise DeliveryError("file size changed during verification")
  }
  bytes
}

///|
fn verify_read_error(role : String, path : String, error : Error) -> Int32 {
  let message = match error {
    DeliveryError(message) => message
    other => "\{other}"
  }
  println("instrument: failed to read \{role} '\{path}': \{message}")
  2
}

///|
async fn verify_delivery_command(args : Array[String]) -> Int32 noraise {
  guard args is ["verify", wasm_path, "--report", manifest_path] else {
    println(
      "instrument: usage: instrument verify <out.wasm> --report <manifest.json>",
    )
    return 2
  }
  let manifest = read_delivery_file(manifest_path) catch {
    error => return verify_read_error("manifest", manifest_path, error)
  }
  let wasm = read_delivery_file(wasm_path) catch {
    error => return verify_read_error("Wasm", wasm_path, error)
  }
  match verify_delivery_manifest(wasm, manifest) {
    Ok(_) => {
      println("verified '\{wasm_path}' against '\{manifest_path}'")
      0
    }
    Err(error) => {
      println("instrument: \{error}")
      2
    }
  }
}
