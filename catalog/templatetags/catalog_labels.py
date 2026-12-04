from pathlib import Path

from django import template

register = template.Library()

RUSSIAN_LABELS = {
    "Southern Federal University": "Южный федеральный университет",
    "Institute of Computer Technologies and Information Security":
        "Институт компьютерных технологий и информационной безопасности",
    "Institute of Mathematics, Mechanics and Computer Sciences":
        "Институт математики, механики и компьютерных наук",
    "Applied Informatics": "Прикладная информатика",
    "Information Security": "Информационная безопасность",
    "Applied Mathematics and Informatics": "Прикладная математика и информатика",
    "Introduction to Programming": "Основы программирования",
    "Discrete Mathematics": "Дискретная математика",
    "Linear Algebra": "Линейная алгебра",
    "Databases": "Базы данных",
    "Operating Systems": "Операционные системы",
    "Computer Networks": "Компьютерные сети",
    "Probability Theory": "Теория вероятностей",
    "Software Engineering": "Программная инженерия",
    "Lecture": "Лекция",
    "Practical class": "Практикум",
    "Laboratory work": "Лабораторная работа",
    "Test": "Контрольная",
    "Exam": "Экзаменационные материалы",
    "Presentation": "Презентация",
    "File": "Файл",
    "Coursework": "Курсовая работа",
}


@register.filter
def catalog_label(name):
    return RUSSIAN_LABELS.get(name, name)


@register.filter
def semester_course(semester):
    return (semester + 1) // 2


@register.filter
def file_format(filename):
    return Path(filename).suffix[1:].upper()


@register.filter
def material_noun(count):
    if 11 <= count % 100 <= 14:
        return "материалов"
    if count % 10 == 1:
        return "материал"
    if 2 <= count % 10 <= 4:
        return "материала"
    return "материалов"
