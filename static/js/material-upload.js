const curriculum = JSON.parse(document.getElementById("upload-curriculum").textContent);
const program = document.getElementById("id_program");
const discipline = document.getElementById("id_discipline");
const semester = document.getElementById("id_semester");
const semesters = Array.from(semester.options);
const disciplinePlaceholder = discipline.options[0];

function updateSemesters() {
    const selected = semester.value;
    const allowed = new Set(curriculum
        .filter(([programId, disciplineId]) =>
            String(programId) === program.value && String(disciplineId) === discipline.value)
        .map(([, , term]) => String(term)));
    semester.replaceChildren(...semesters.filter(option =>
        !option.value || !discipline.value || allowed.has(option.value)));
    semester.value = Array.from(semester.options).some(option => option.value === selected)
        ? selected
        : "";
}

function updateDisciplines() {
    const selected = discipline.value;
    const allowed = new Map(curriculum
        .filter(([programId]) => String(programId) === program.value)
        .map(([, disciplineId, , label]) => [String(disciplineId), label]));
    discipline.replaceChildren(disciplinePlaceholder,
        ...Array.from(allowed, ([id, label]) => new Option(label, id)));
    disciplinePlaceholder.text = !program.value
        ? "Сначала выберите программу"
        : allowed.size ? "Выберите дисциплину" : "В учебном плане нет дисциплин";
    discipline.value = allowed.has(selected) ? selected : "";
    updateSemesters();
}

program.addEventListener("change", updateDisciplines);
discipline.addEventListener("change", updateSemesters);
updateDisciplines();
