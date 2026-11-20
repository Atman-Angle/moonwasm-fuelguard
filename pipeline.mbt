///|
pub struct Pipeline {
  passes : Array[&Pass]
  config : InstrumentConfig?
}

///|
pub fn Pipeline::new(passes : Array[&Pass]) -> Self {
  { passes: passes.copy(), config: None, }
}

///|
pub fn Pipeline::builtin(config : InstrumentConfig) -> Self {
  { passes: [], config: Some(config), }
}

///|
fn check_pipeline_config(
  config : InstrumentConfig,
) -> Result[Unit, InstrumentError] {
  if !(config.codegen() is P0) && !(config.profile() is ProductionV1) {
    return Err(
      UnsupportedFeature("shared or hybrid codegen requires production-v1"),
    )
  }
  if config.profile() is ProductionV1 {
    if config.stack_config() is None {
      return Err(
        UnsupportedFeature(
          "production-v1 requires --max-stack-units and --max-call-depth",
        ),
      )
    }
  } else if config.stack_config() is Some(_) {
    return Err(UnsupportedFeature("stack limits require production-v1"))
  }
  if config.profile() is Legacy &&
    config.guard_config().allowed_imports().length() > 0 {
    return Err(
      UnsupportedFeature(
        "allow-import requires production-v1 or fuel-growth-v1",
      ),
    )
  }
  Ok(())
}

///|
/// The fuel-only benchmark mode keeps the production meter and emits no production marker.
/// Stage callbacks observe the start of each named phase.
pub fn Pipeline::run(
  self : Self,
  wasm_module : @lib.Module,
  manifest~ : Bool = false,
  fuel_only~ : Bool = false,
  stage~ : (String) -> Unit = fn(_) { () },
) -> Result[PassResult, InstrumentError] {
  stage("input_policy")
  if fuel_only {
    guard self.config is Some(config) &&
      config.profile() is ProductionV1 &&
      config.codegen() is P0 &&
      !manifest else {
      return Err(
        UnsupportedFeature(
          "fuel-only benchmark requires production-v1 P0 settings without manifest",
        ),
      )
    }
  }
  if self.config is Some(config) {
    if check_pipeline_config(config) is Err(error) {
      return Err(error)
    }
    if !(config.profile() is Legacy) {
      if check_production_input(wasm_module, config.guard_config())
        is Err(error) {
        return Err(error)
      }
    }
  }
  stage("validate_input")
  if validate_wasm(wasm_module, "input") is Err(error) {
    return Err(error)
  }
  stage("input_limits")
  if check_input(wasm_module) is Err(error) {
    return Err(error)
  }
  match self.config {
    Some(config) => run_builtin(config, wasm_module, manifest, fuel_only, stage)
    None => run_experimental(self.passes, wasm_module, stage)
  }
}

///|
fn run_experimental(
  passes : Array[&Pass],
  input : @lib.Module,
  stage : (String) -> Unit,
) -> Result[PassResult, InstrumentError] {
  let mut current = input
  let stages = []
  let notes = ["profile: experimental custom passes"]
  for pass in passes {
    stage("experimental_rewrite")
    let result = match pass.apply(current) {
      Ok(result) => result
      Err(error) => return Err(error)
    }
    let name = result.pass_name()
    stage("validate_experimental")
    if validate_wasm(result.output(), name) is Err(error) {
      return Err(error)
    }
    stages.push(name)
    notes.append(result.notes())
    current = result.output()
  }
  for @lib.CustomSec(@lib.Name(name), _) in current.custom_secs {
    if name.to_owned() == instrument_marker {
      return Err(
        PipelineAuditFailed(
          "custom pass output cannot claim the built-in pipeline marker",
        ),
      )
    }
  }
  stage("validate_pipeline_output")
  match validate_wasm(current, "before encode") {
    Ok(_) => Ok(PassResult::new("pipeline", current, notes~, stages~))
    Err(error) => Err(error)
  }
}

///|
fn run_builtin(
  config : InstrumentConfig,
  source : @lib.Module,
  manifest : Bool,
  fuel_only : Bool,
  stage : (String) -> Unit,
) -> Result[PassResult, InstrumentError] {
  // The built-in plans derive production site IDs from the function facts.
  let semantic = analyze_semantic_impl(source, false, stage)
  stage("rewrite_plan")
  let sites = config.stack_config().map(fn(_) { plan_stack_sites(source) })
  let codegen = config.codegen()
  let fuel_plan = plan_fuel(semantic, sites, source, codegen~)
  let charge_helper = if fuel_plan.any(fn(plan) {
      (plan.shared_charge || codegen is P2Prefix || codegen.uses_join_spans()) &&
      plan.site_end > plan.site_start
    }) {
    Some(func_index(semantic.module_index.function_count()))
  } else {
    None
  }
  let join_shared = if codegen.uses_compact_join() &&
    fuel_plan.any(fn(plan) { plan.shared_charge }) {
    Some(func_index(semantic.module_index.function_count() + 1))
  } else {
    None
  }
  let fuel_helpers = (if charge_helper is Some(_) { 1 } else { 0 }) +
    (if join_shared is Some(_) { 1 } else { 0 })
  let site_count = match sites {
    Some(sites) => sites.count
    None => fuel_plan.last().map(fn(plan) { plan.site_end }).unwrap_or(0)
  }
  let growth_plan = match
    plan_growth(
      source,
      semantic,
      Some(config.guard_config()),
      fuel_plan,
      metering_only=fuel_only,
      fuel_helpers~,
    ) {
    Ok(plan) => plan
    Err(error) => return Err(error)
  }
  let stack_plan = match sites {
    Some(_) if fuel_only => None
    Some(sites) =>
      match plan_stack(source, sites, growth_plan, fuel_plan, fuel_helpers~) {
        Ok(plan) => Some(plan)
        Err(error) => return Err(error)
      }
    None => None
  }
  stage("fuel_state")
  let (fuel, fuel_note) = match
    emit_fuel(
      config.fuel(),
      source,
      fuel_plan,
      site_count,
      charge_helper~,
      join_shared~,
      codegen~,
      stage~,
    ) {
    Ok(result) => result
    Err(error) => return Err(error)
  }
  stage("growth_rewrite")
  let growth = match
    emit_growth(
      fuel,
      growth_plan,
      semantic.module_index.type_count + fuel_helpers,
      stage~,
    ) {
    Ok(result) => result
    Err(error) => return Err(error)
  }
  if fuel_only {
    stage("validate_pipeline_output")
    if validate_wasm(growth.output(), "fuel-only output") is Err(error) {
      return Err(error)
    }
    stage("result")
    return Ok(
      PassResult::new(
        "pipeline",
        growth.output(),
        notes=["experimental fuel-only benchmark", fuel_note],
        stages=["FuelPass", "GrowCharge"],
      ),
    )
  }
  let stages = ["FuelPass", growth.pass_name()]
  let notes = [fuel_note]
  notes.append(growth.notes())
  let output = if (stack_plan, config.stack_config())
    is (Some(plan), Some(limits)) {
    stage("stack_rewrite")
    match
      apply_stack(
        growth.output(),
        fuel,
        plan,
        limits,
        packed=codegen.uses_packed_stack(),
        reuse_checked_bound=codegen is JoinSpanCompactV2,
        stage~,
      ) {
      Ok(result) => {
        stages.push(result.pass_name())
        notes.append(result.notes())
        result.output()
      }
      Err(error) => return Err(error)
    }
  } else {
    growth.output()
  }
  stage("audit_references")
  let stack_layout = if config.profile() is Legacy {
    []
  } else {
    if audit_pipeline(source, fuel, output, fuel_plan, growth_plan, stack_plan)
      is Err(error) {
      return Err(error)
    }
    match finalize_stack_layout(source, output, stage~) {
      Ok(layout) => {
        notes.push(
          "stack audit: \{stack_model_version}, functions=\{layout.length()}",
        )
        layout
      }
      Err(error) => return Err(error)
    }
  }
  stage("artifact_marker")
  let profile = match config.profile() {
    ProductionV1 => "production-v1"
    FuelGrowthV1 => "fuel-growth-v1"
    Legacy => "legacy"
  }
  let payload = builtin_artifact_marker(config.profile(), codegen)
  let sections = output.custom_secs.copy()
  sections.push(
    @lib.CustomSec::new(@lib.Name::from_string(instrument_marker), payload),
  )
  let output = output.with_custom_secs(sections)
  stage("validate_pipeline_output")
  if validate_wasm(output, "before encode") is Err(error) {
    return Err(error)
  }
  stage("result")
  notes.push(
    if config.profile() is Legacy {
      "profile: legacy compatibility"
    } else {
      "profile: " + profile
    },
  )
  let manifest_details = if manifest {
    Some(
      builtin_manifest_details(
        config, semantic, source, output, fuel_plan, sites, profile,
      ),
    )
  } else {
    None
  }
  Ok(
    PassResult::new(
      "pipeline",
      output,
      notes~,
      stack_layout~,
      stages~,
      manifest_details~,
    ),
  )
}
