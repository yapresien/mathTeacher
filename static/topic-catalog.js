/* =========================================================================
   Shared topic + subtopic catalog.
   Used by Dashboard workflow selection dialogs (Practice / Drill / Take Test)
   and by the whiteboard in-session scope selector so every workflow offers
   the same extensive list of VCE Methods and Specialist subtopics.
   ========================================================================= */
(function () {
  "use strict";

  const TOPICS = [
    {
      slug: "functions_and_graphs",
      label: "Functions & Graphs",
      methods: [
        ["domain_and_range", "Domain, Range & Maximal Intervals"],
        ["inverse_function", "Inverse Functions & Restrictions"],
        ["composite_function", "Composite Functions"],
        ["asymptotes", "Hyperbolas, Truncus & Asymptotes"],
      ],
      specialist: [
        ["partial_fractions", "Rational Functions & Partial Fractions"],
        ["oblique_or_rational_function", "Oblique & Vertical Asymptotes"],
        ["conic_sections", "Ellipses, Hyperbolas & Conics"],
        ["complex_numbers", "Complex Numbers, De Moivre, nth Roots & Conjugate Roots"],
      ],
    },
    {
      slug: "exponentials_logs_and_trig",
      label: "Exponentials, Logs & Trig",
      methods: [
        ["exponential_equations", "Exponential Graphs & Equations"],
        ["logarithm_laws", "Logarithm Laws & Natural Logs (log_e)"],
        ["circular_functions", "Circular Functions: Period & Amplitude"],
        ["equation_solving", "Solving Trig Equations in Radians"],
      ],
      specialist: [
        ["inverse_circular_trig", "Inverse Circular Functions (arcsin, arccos, arctan)"],
        ["reciprocal_trig", "Reciprocal Trig Functions (sec, csc, cot)"],
        ["compound_or_double_angle", "Compound & Double-Angle Identities"],
        ["linear_trig_combination", "Harmonic Form: R cos(x - alpha)"],
      ],
    },
    {
      slug: "differentiation",
      label: "Differentiation",
      methods: [
        ["power_and_linearity", "Powers, Tangents & Normals"],
        ["chain_rule", "Composite Functions (Chain Rule)"],
        ["product_rule", "Products of Functions (Product Rule)"],
        ["quotient_rule", "Quotients of Functions (Quotient Rule)"],
        ["chain_rule + product_rule", "Stationary Points & Combined Product-Chain"],
        ["chain_rule + quotient_rule", "Combined Quotient-Chain Applications"],
      ],
      specialist: [
        ["inverse_circular_trig", "Derivatives of Inverse Circular Functions"],
        ["implicit_relation", "Implicit Differentiation, Related Rates & Concavity"],
        ["parametric_derivative", "Parametric Curves & Derivatives"],
        ["variable_base_and_exponent", "Logarithmic Differentiation"],
      ],
    },
    {
      slug: "integration",
      label: "Integration",
      methods: [
        ["antiderivative", "Antiderivatives & Standard Forms"],
        ["definite_integral", "Definite Integrals & Fundamental Theorem"],
        ["area_calculation", "Area Under & Between Curves"],
        ["average_value", "Average Value of a Function"],
      ],
      specialist: [
        ["integration_by_substitution", "Integration by Substitution"],
        ["integration_by_parts", "Integration by Parts, Reduction & Arc/Surface Length"],
        ["inverse_circular_integral", "Inverse Circular Antiderivatives"],
        ["differential_equation", "Differential Equations, Slope Fields & Euler Method"],
      ],
    },
    {
      slug: "probability_and_statistics",
      label: "Probability & Statistics",
      methods: [
        ["binomial_distribution", "Discrete & Binomial Distributions"],
        ["continuous_pdf", "Continuous Probability Density Functions"],
        ["normal_distribution", "Normal Distribution & Z-Scores"],
        ["statistical_inference", "Sampling & Proportion Confidence Intervals"],
      ],
      specialist: [
        ["linear_combination_of_rvs", "Linear Combinations of Random Variables"],
        ["sample_mean_and_clt", "Sample Mean & Central Limit Theorem"],
        ["confidence_interval_for_mean", "Confidence Intervals for the Mean"],
        ["hypothesis_testing", "Hypothesis Testing, p-Values & Errors"],
      ],
    },
  ];

  const BY_SLUG = {};
  TOPICS.forEach(function (topic) {
    BY_SLUG[topic.slug] = topic;
  });

  function getTopic(slug) {
    return BY_SLUG[String(slug || "").toLowerCase()] || null;
  }

  function populateTopicSelect(select, selected) {
    if (!select) return;
    const wanted = selected != null ? String(selected).toLowerCase() : select.value;
    select.innerHTML = "";
    TOPICS.forEach(function (topic) {
      const opt = document.createElement("option");
      opt.value = topic.slug;
      opt.textContent = topic.label;
      select.appendChild(opt);
    });
    select.value = BY_SLUG[wanted] ? wanted : "differentiation";
  }

  function subtopicEntries(topicSlug, track) {
    const entry = getTopic(topicSlug);
    if (!entry) return [];
    const specialist = String(track || "METHODS").toUpperCase() === "SPECIALIST";
    const out = [];
    (entry.methods || []).forEach(function (item) {
      out.push({ key: item[0], label: item[1], group: specialist ? "Core (Methods)" : "" });
    });
    if (specialist) {
      (entry.specialist || []).forEach(function (item) {
        out.push({ key: item[0], label: item[1], group: "Specialist Extensions" });
      });
    }
    return out;
  }

  function populateSubtopicSelect(select, topicSlug, track, selected) {
    if (!select) return;
    const entry = getTopic(topicSlug) || TOPICS[0];
    const wanted = selected != null ? String(selected) : select.value;
    const specialist = String(track || "METHODS").toUpperCase() === "SPECIALIST";
    const items = subtopicEntries(entry.slug, track);
    select.innerHTML = "";

    const allOpt = document.createElement("option");
    allOpt.value = "";
    allOpt.textContent = "All " + entry.label + " Subtopics";
    select.appendChild(allOpt);

    if (specialist) {
      const coreGroup = document.createElement("optgroup");
      coreGroup.label = "Core (Methods)";
      const extGroup = document.createElement("optgroup");
      extGroup.label = "Specialist Extensions";
      items.forEach(function (item) {
        const opt = document.createElement("option");
        opt.value = item.key;
        opt.textContent = item.label;
        (item.group === "Specialist Extensions" ? extGroup : coreGroup).appendChild(opt);
      });
      if (coreGroup.children.length) select.appendChild(coreGroup);
      if (extGroup.children.length) select.appendChild(extGroup);
    } else {
      items.forEach(function (item) {
        const opt = document.createElement("option");
        opt.value = item.key;
        opt.textContent = item.label;
        select.appendChild(opt);
      });
    }

    const hasWanted = Array.prototype.some.call(
      select.options,
      function (opt) { return opt.value === wanted; }
    );
    select.value = wanted && hasWanted ? wanted : "";
  }

  function subtopicLabel(topicSlug, key) {
    if (!key) return "";
    const entry = getTopic(topicSlug);
    if (!entry) return "";
    const all = (entry.methods || []).concat(entry.specialist || []);
    for (let i = 0; i < all.length; i++) {
      if (all[i][0] === key) return all[i][1];
    }
    return "";
  }

  window.MM_TOPICS = TOPICS;
  window.MM_TOPIC_BY_SLUG = BY_SLUG;
  window.MM_getTopic = getTopic;
  window.MM_populateTopicSelect = populateTopicSelect;
  window.MM_populateSubtopicSelect = populateSubtopicSelect;
  window.MM_subtopicLabel = subtopicLabel;
})();
