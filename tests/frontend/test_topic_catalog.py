def test_topic_catalog_populates_methods_and_specialist_subtopics(browser, browser_base_url):
    browser.reset(browser_base_url)
    result = browser.eval(
        """(() => {
          const topics = window.MM_TOPICS.map(t => t.slug);
          const diff = window.MM_getTopic('DIFFERENTIATION');
          const missing = window.MM_getTopic('nope');
          const label = window.MM_subtopicLabel('differentiation', 'chain_rule');
          const specialistLabel = window.MM_subtopicLabel('integration', 'integration_by_parts');
          const unknownLabel = window.MM_subtopicLabel('differentiation', 'nope');

          const topicSelect = document.createElement('select');
          document.body.appendChild(topicSelect);
          window.MM_populateTopicSelect(topicSelect, 'integration');
          const topicValue = topicSelect.value;
          const topicOptions = Array.from(topicSelect.options).map(o => o.value);
          window.MM_populateTopicSelect(topicSelect, 'not-a-topic');
          const topicFallback = topicSelect.value;

          const subSelect = document.createElement('select');
          document.body.appendChild(subSelect);
          window.MM_populateSubtopicSelect(subSelect, 'integration', 'METHODS', 'definite_integral');
          const methods = Array.from(subSelect.options).map(o => o.value);
          const methodsGroups = subSelect.querySelectorAll('optgroup').length;
          const methodsValue = subSelect.value;

          window.MM_populateSubtopicSelect(subSelect, 'integration', 'SPECIALIST', 'integration_by_parts');
          const specialist = Array.from(subSelect.options).map(o => o.value);
          const groupLabels = Array.from(subSelect.querySelectorAll('optgroup')).map(g => g.label);
          const groupCounts = Array.from(subSelect.querySelectorAll('optgroup')).map(g => g.children.length);
          const specialistValue = subSelect.value;

          window.MM_populateSubtopicSelect(subSelect, 'integration', 'SPECIALIST', 'not-a-subtopic');
          const invalidValue = subSelect.value;

          topicSelect.remove();
          subSelect.remove();
          return {
            topics, diffLabel: diff && diff.label, missing,
            label, specialistLabel, unknownLabel,
            topicValue, topicOptions, topicFallback,
            methods, methodsGroups, methodsValue,
            specialist, groupLabels, groupCounts, specialistValue, invalidValue,
          };
        })()"""
    )
    assert len(result["topics"]) == 5
    assert result["topics"] == [
        "functions_and_graphs",
        "exponentials_logs_and_trig",
        "differentiation",
        "integration",
        "probability_and_statistics",
    ]
    assert result["diffLabel"] == "Differentiation"
    assert result["missing"] is None
    assert result["label"] == "Composite Functions (Chain Rule)"
    assert result["specialistLabel"] == "Integration by Parts, Reduction & Arc/Surface Length"
    assert result["unknownLabel"] == ""
    assert result["topicValue"] == "integration"
    assert len(result["topicOptions"]) == 5
    assert result["topicOptions"][0] == "functions_and_graphs"
    assert result["topicFallback"] == "differentiation"
    assert result["methods"] == ["", "antiderivative", "definite_integral", "area_calculation", "average_value"]
    assert result["methodsGroups"] == 0
    assert result["methodsValue"] == "definite_integral"
    assert "integration_by_parts" in result["specialist"]
    assert "integration_by_substitution" in result["specialist"]
    assert len(result["specialist"]) == 9
    assert result["groupLabels"] == ["Core (Methods)", "Specialist Extensions"]
    assert result["groupCounts"] == [4, 4]
    assert result["specialistValue"] == "integration_by_parts"
    assert result["invalidValue"] == ""
    assert not browser.errors
